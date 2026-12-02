"""Quán dùng chung, quán đã lưu của từng người (user_places) và rating.

Một quán trong kết quả job chỉ có vị trí (job_id, index). Ở đây nó được gán một id ổn định của MealMeal để
rating, list và gợi ý cộng dồn được qua nhiều video và nhiều người.

Nhận diện chỉ dựa trên tên + địa chỉ (chưa có place_id/toạ độ). Gộp nhầm nặng hơn tách đôi (rating của quán này
đổ sang quán khác), nên quy tắc thiên về giữ riêng khi nghi ngờ:
  A. cùng (job_id, index) với một quán đã có  → chính là quán đó (người khác lưu cùng video);
  B. cùng quận + tên rất giống + cả hai địa chỉ có số nhà và số nhà giống nhau + tên không quá chung → gộp;
  còn lại → tạo quán mới.
"""
import json
import re
import secrets
import sqlite3

from rapidfuzz import fuzz

from ..core import db
from ..extraction import jobs
from ..accounts import users
from ..extraction.schema import Job, Place
from ..social import service as social
from .resolver import norm

NAME_MERGE_RATIO = 92          # fuzz.ratio trên tên đã chuẩn hoá (0-100)
_STOP = {"quan", "nha", "hang", "tiem", "cua", "an", "the", "of"}
_GENERIC = {"pho", "bun", "com", "banh", "mi", "hu", "tieu", "cafe", "ca", "phe", "tra", "sua", "oc", "lau",
            "nuong", "quan", "nha", "hang", "an", "vat", "bar", "pub", "tiem", "bo", "ga", "vit", "che", "kem"}
_DISTRICT = re.compile(r"\b(?:quan|q|district|d)\s*\.?\s*0*(\d{1,2})\b")
_HOUSE = re.compile(r"^\s*(?:so\s+)?(\d+[a-z]?(?:\s*/\s*\d+[a-z]?)*)\b")


def district_key(p: Place) -> str:
    """'Quận 4' / 'Q.4' / 'District 4' → 'q4'; tên quận chữ → bỏ dấu; rỗng nếu không rõ."""
    d, a = norm(p.district), norm(p.address)
    for t in (d, a):
        m = _DISTRICT.search(t)
        if m:
            return f"q{m.group(1)}"
    return re.sub(r"^(huyen|tp|thanh pho|phuong)\s+", "", d)


def house_number(address: str | None) -> str | None:
    m = _HOUSE.match(norm(address))
    return re.sub(r"\s+", "", m.group(1)) if m else None


def _name_tokens(name: str) -> list[str]:
    return [t for t in norm(name).split() if t not in _STOP]


def is_generic(name: str) -> bool:
    """Tên quá chung ('Phở', 'Cà phê', 'Quán ốc') thì không thể coi là cùng quán chỉ vì tên giống."""
    toks = _name_tokens(name)
    return len(toks) < 2 or all(t in _GENERIC for t in toks)


def _find_by_origin(conn: sqlite3.Connection, job_id: str, idx: int) -> int | None:
    r = conn.execute(
        "SELECT up.shared_place_id FROM user_place_sources s JOIN user_places up ON up.id=s.user_place_id "
        "WHERE s.job_id=? AND s.idx=? LIMIT 1", (job_id, idx)).fetchone()
    return canonical(conn, r["shared_place_id"]) if r else None


def canonical(conn: sqlite3.Connection, shared_id: int) -> int:
    """Theo bảng alias tới quán hiện hành (quán đã bị gộp vào quán khác)."""
    seen = set()
    while shared_id not in seen:
        seen.add(shared_id)
        r = conn.execute("SELECT shared_place_id FROM place_alias WHERE alias_id=?", (shared_id,)).fetchone()
        if not r:
            break
        shared_id = r["shared_place_id"]
    return shared_id


def _find_by_text(conn: sqlite3.Connection, name: str, dkey: str, house: str | None) -> int | None:
    if not dkey or not house or is_generic(name):
        return None
    n = norm(name)
    for r in conn.execute("SELECT id, norm_name, house_number FROM shared_places "
                          "WHERE norm_district=? AND house_number=?", (dkey, house)):
        if fuzz.ratio(n, r["norm_name"]) >= NAME_MERGE_RATIO:
            return canonical(conn, r["id"])
    return None


def find_or_create(conn: sqlite3.Connection, job_id: str, idx: int, p: Place) -> int:
    found = _find_by_origin(conn, job_id, idx)
    if found:
        return found
    dkey, house = district_key(p), house_number(p.resolved_address or p.address)
    found = _find_by_text(conn, p.name, dkey, house)
    if found:
        return found
    return conn.execute(
        "INSERT INTO shared_places(name,norm_name,address,district,norm_district,house_number,city,lat,lon,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (p.name, norm(p.name), p.resolved_address or p.address, p.district, dkey, house, p.city,
         p.lat, p.lon, db.now())).lastrowid


# ---------- đồng bộ từ kết quả job ----------
def _sync_video(conn: sqlite3.Connection, user_id: int, item_id: int, job: Job, resurrect: bool) -> None:
    now = db.now()
    for idx, p in enumerate(job.result.places):
        if not p.name:
            continue
        sid = find_or_create(conn, job.id, idx, p)
        up = conn.execute("SELECT id, deleted_at FROM user_places WHERE user_id=? AND shared_place_id=?",
                          (user_id, sid)).fetchone()
        if up is None:
            upid = conn.execute(
                "INSERT INTO user_places(user_id,shared_place_id,created_at,updated_at) VALUES(?,?,?,?)",
                (user_id, sid, now, now)).lastrowid
        else:
            upid = up["id"]
            if up["deleted_at"] and resurrect:
                conn.execute("UPDATE user_places SET deleted_at=NULL, updated_at=? WHERE id=?", (now, upid))
        conn.execute("INSERT OR REPLACE INTO user_place_sources(user_place_id,user_video_id,job_id,idx) "
                     "VALUES(?,?,?,?)", (upid, item_id, job.id, idx))


def sync_job(job_id: str, resurrect: bool = False) -> None:
    """Tạo/cập nhật quán đã lưu cho mọi người đang có video của job này. Idempotent.
    resurrect=True khi người dùng chủ động lưu lại video: quán họ đã bỏ lưu từ video đó được khôi phục."""
    job = jobs.get_job(job_id)
    if not job or not job.result or job.status not in ("done", "partial"):
        return
    with db._lock, db.connect() as conn:
        for r in conn.execute("SELECT id, user_id FROM user_videos WHERE job_id=? AND deleted_at IS NULL",
                              (job_id,)).fetchall():
            _sync_video(conn, r["user_id"], r["id"], job, resurrect)


def sync_all() -> int:
    """Quét mọi job đã xong có người lưu (chạy lúc khởi động: phủ dữ liệu cũ, claim-jobs, enrich)."""
    with db.connect() as conn:
        ids = [r["job_id"] for r in conn.execute(
            "SELECT DISTINCT v.job_id FROM user_videos v JOIN jobs j ON j.id=v.job_id "
            "WHERE v.deleted_at IS NULL AND j.status IN ('done','partial')")]
    for jid in ids:
        sync_job(jid)
    return len(ids)


def on_video_removed(user_id: int, item_id: int) -> None:
    """Xoá video khỏi thư viện: quán chỉ đến từ video đó thì cũng bị ẩn (rating giữ lại, khôi phục khi lưu lại)."""
    now = db.now()
    with db._lock, db.connect() as conn:
        for r in conn.execute("SELECT DISTINCT user_place_id FROM user_place_sources WHERE user_video_id=?",
                              (item_id,)).fetchall():
            left = conn.execute(
                "SELECT 1 FROM user_place_sources s JOIN user_videos v ON v.id=s.user_video_id "
                "WHERE s.user_place_id=? AND v.deleted_at IS NULL AND v.id<>? LIMIT 1",
                (r["user_place_id"], item_id)).fetchone()
            borrowed = conn.execute("SELECT 1 FROM user_place_borrowed WHERE user_place_id=?",
                                    (r["user_place_id"],)).fetchone()
            if not left and not borrowed:
                conn.execute("UPDATE user_places SET deleted_at=?, updated_at=? WHERE id=? AND deleted_at IS NULL",
                             (now, now, r["user_place_id"]))


# ---------- đọc ----------
def list_places(user_id: int, ids: list[int] | None = None, with_friends: bool = True) -> list[dict]:
    """Quán đã lưu của user, đã gộp qua các video. Dữ liệu chi tiết lấy từ video mới nhất còn trong thư viện;
    quán lưu từ list/link của người khác (không có video riêng) lấy từ nguồn của người chia sẻ."""
    id_filter = f" AND up.id IN ({','.join('?' * len(ids))})" if ids is not None else ""
    if ids is not None and not ids:
        return []
    with db.connect() as conn:
        ups = conn.execute(
            "SELECT up.id, up.shared_place_id, up.stars, up.comment, up.rated_at, up.created_at, up.updated_at, "
            "up.visibility, up.share_token, sp.name FROM user_places up "
            "JOIN shared_places sp ON sp.id=up.shared_place_id "
            "WHERE up.user_id=? AND up.deleted_at IS NULL" + id_filter, [user_id, *(ids or [])]).fetchall()
        src = conn.execute(
            "SELECT s.user_place_id, s.job_id, s.idx, v.id AS item_id, v.url, v.updated_at "
            "FROM user_place_sources s JOIN user_videos v ON v.id=s.user_video_id "
            "WHERE v.user_id=? AND v.deleted_at IS NULL", (user_id,)).fetchall()
        borrowed = {r["user_place_id"]: r for r in conn.execute(
            "SELECT b.user_place_id, b.job_id, b.idx, b.from_user_id FROM user_place_borrowed b "
            "JOIN user_places up ON up.id=b.user_place_id WHERE up.user_id=?", (user_id,))}
    from_profiles = users.public_profiles([b["from_user_id"] for b in borrowed.values() if b["from_user_id"]])
    default_vis = social.get_default_visibility(user_id)
    by_place: dict[int, list] = {}
    for s in src:
        by_place.setdefault(s["user_place_id"], []).append(s)
    cache: dict[str, Job | None] = {}

    def job(jid: str) -> Job | None:
        if jid not in cache:
            cache[jid] = jobs.get_job(jid)
        return cache[jid]

    out = []
    for up in ups:
        srcs = sorted(by_place.get(up["id"], []), key=lambda s: s["updated_at"], reverse=True)
        bor = borrowed.get(up["id"])
        if not srcs and not bor:
            continue
        sources, place = [], None
        for s in srcs:
            j = job(s["job_id"])
            if not j or not j.result or s["idx"] >= len(j.result.places):
                continue
            if place is None:
                place = j.result.places[s["idx"]]
            sources.append({"item_id": s["item_id"], "job_id": s["job_id"], "index": s["idx"], "url": s["url"],
                            "title": j.result.title, "thumbnail": j.result.thumbnail,
                            "saved_at": s["updated_at"]})
        if place is None and bor:  # chỉ có nguồn mượn: dùng vị trí (job_id, idx) của người chia sẻ
            j = job(bor["job_id"])
            if j and j.result and bor["idx"] < len(j.result.places):
                place = j.result.places[bor["idx"]]
                sources.append({"item_id": None, "job_id": bor["job_id"], "index": bor["idx"], "url": j.url,
                                "title": j.result.title, "thumbnail": j.result.thumbnail,
                                "saved_at": up["created_at"]})
        if place is None:
            continue
        out.append({"id": up["id"], "shared_place_id": up["shared_place_id"], "place": json.loads(place.model_dump_json()),
                    "stars": up["stars"], "comment": up["comment"], "rated_at": up["rated_at"],
                    "saved_at": up["created_at"], "updated_at": srcs[0]["updated_at"] if srcs else up["updated_at"],
                    "sources": sources, "visibility": up["visibility"],
                    "effective_visibility": up["visibility"] or default_vis, "share_token": up["share_token"],
                    "saved_from": from_profiles.get(bor["from_user_id"]) if bor and not srcs else None})
    if with_friends:
        _attach_friends(user_id, out)
    else:
        for p in out:
            p["friends"], p["friends_avg"], p["friends_rated"] = [], None, 0
    out.sort(key=lambda x: x["updated_at"], reverse=True)
    return out


def _attach_friends(user_id: int, places: list[dict]) -> None:
    """Gắn sao/nhận xét của bạn bè đã lưu cùng quán (chỉ phần họ để mức 'bạn bè') và điểm trung bình."""
    friends = social.friend_ids(user_id)
    for p in places:
        p["friends"], p["friends_avg"], p["friends_rated"] = [], None, 0
    if not friends or not places:
        return
    sids = list({p["shared_place_id"] for p in places})
    with db.connect() as conn:
        rows = conn.execute(
            f"SELECT up.user_id, up.shared_place_id, up.stars, up.comment, up.rated_at, up.visibility "
            f"FROM user_places up JOIN shared_places sp ON sp.id=up.shared_place_id "
            # quán chưa có địa chỉ thì chưa đủ thông tin để chia sẻ (INTENT: xác nhận trước khi chia sẻ)
            f"WHERE up.deleted_at IS NULL AND COALESCE(sp.address, '') <> '' "
            f"AND up.user_id IN ({','.join('?' * len(friends))}) "
            f"AND up.shared_place_id IN ({','.join('?' * len(sids))})", [*friends, *sids]).fetchall()
    hidden = social.private_by_default(friends)
    prof = users.public_profiles(friends)
    by_sid: dict[int, list] = {}
    for r in rows:
        if (r["visibility"] or ("private" if r["user_id"] in hidden else "friends")) not in ("friends", "link"):
            continue  # bạn này để quán đó ở chế độ riêng tư
        by_sid.setdefault(r["shared_place_id"], []).append(r)
    for p in places:
        rs = sorted(by_sid.get(p["shared_place_id"], []), key=lambda r: (r["stars"] is None, -(r["stars"] or 0)))
        p["friends"] = [{**prof[r["user_id"]], "stars": r["stars"], "comment": r["comment"],
                         "rated_at": r["rated_at"]} for r in rs if r["user_id"] in prof]
        rated = [r["stars"] for r in rs if r["stars"]]
        p["friends_rated"] = len(rated)
        p["friends_avg"] = round(sum(rated) / len(rated), 1) if rated else None


# ---------- rating / bỏ lưu ----------
def set_rating(user_id: int, user_place_id: int, stars: int | None, comment: str | None) -> bool:
    """stars=None xoá rating. False nếu quán không thuộc user hoặc đã bỏ lưu."""
    comment = (comment or "").strip()[:300] or None
    now = db.now()
    with db._lock, db.connect() as conn:
        return bool(conn.execute(
            "UPDATE user_places SET stars=?, comment=?, rated_at=?, updated_at=? "
            "WHERE id=? AND user_id=? AND deleted_at IS NULL",
            (stars, comment if stars else None, now if stars else None, now, user_place_id, user_id)).rowcount)


def remove_place(user_id: int, user_place_id: int) -> bool:
    """Bỏ lưu quán: ẩn khỏi thư viện và ẩn rating (không xoá). Lưu lại video chứa quán sẽ khôi phục."""
    now = db.now()
    with db._lock, db.connect() as conn:
        return bool(conn.execute(
            "UPDATE user_places SET deleted_at=?, updated_at=? WHERE id=? AND user_id=? AND deleted_at IS NULL",
            (now, now, user_place_id, user_id)).rowcount)


PLACE_VISIBILITIES = (*social.VISIBILITIES, "link")


def _token() -> str:
    return secrets.token_urlsafe(16)


def set_visibility(user_id: int, user_place_id: int, visibility: str | None) -> bool:
    """Ghi đè mức hiển thị của một quán đã lưu (None = theo cài đặt chung). 'link' = bạn bè thấy và ai có link
    cũng xem được thẻ quán; rời khỏi 'link' thì link cũ chết."""
    if visibility is not None and visibility not in PLACE_VISIBILITIES:
        raise ValueError(f"visibility phải thuộc {list(PLACE_VISIBILITIES)} hoặc null")
    with db._lock, db.connect() as conn:
        row = conn.execute("SELECT share_token FROM user_places WHERE id=? AND user_id=? AND deleted_at IS NULL",
                           (user_place_id, user_id)).fetchone()
        if not row:
            return False
        token = (row["share_token"] or _token()) if visibility == "link" else None
        conn.execute("UPDATE user_places SET visibility=?, share_token=?, updated_at=? WHERE id=?",
                     (visibility, token, db.now(), user_place_id))
    return True


def regenerate_place_token(user_id: int, user_place_id: int) -> str | None:
    """Đổi link xem công khai của quán (chỉ khi đang ở mức 'link'). Link cũ vô hiệu."""
    token = _token()
    with db._lock, db.connect() as conn:
        n = conn.execute("UPDATE user_places SET share_token=?, updated_at=? WHERE id=? AND user_id=? "
                         "AND deleted_at IS NULL AND visibility='link'",
                         (token, db.now(), user_place_id, user_id)).rowcount
    return token if n else None


def owned_ids(user_id: int, ids: list[int]) -> set[int]:
    """Trong các id này, cái nào là quán đang lưu (chưa bỏ) của user."""
    if not ids:
        return set()
    with db.connect() as conn:
        return {r[0] for r in conn.execute(
            f"SELECT id FROM user_places WHERE user_id=? AND deleted_at IS NULL AND id IN ({','.join('?' * len(ids))})",
            [user_id, *ids])}


# ---------- thẻ quán để người khác xem ----------
_PUBLIC_FIELDS = ("name", "address", "district", "city", "dishes", "price_range", "price_min", "price_max",
                  "category", "vibe_tags", "review", "opening_hours", "maps_url", "resolved_name",
                  "resolved_address", "lat", "lon")


def public_card(entry: dict, with_rating: bool) -> dict:
    """Chỉ những trường an toàn để người khác thấy: không ghi chú riêng, không bằng chứng/transcript/độ tin cậy."""
    src = entry["sources"][0] if entry["sources"] else None
    card = {"ref": entry["id"], "place": {k: entry["place"].get(k) for k in _PUBLIC_FIELDS},
            "source": {"url": src["url"], "title": src["title"], "thumbnail": src["thumbnail"]} if src else None}
    if with_rating:
        card.update(stars=entry["stars"], comment=entry["comment"])
    return card


def public_place(token: str) -> dict | None:
    """Thẻ quán qua link công khai: {owner, card}. None nếu link sai/đã tắt hoặc chủ đã bị khoá."""
    if not token:
        return None
    with db.connect() as conn:
        r = conn.execute("SELECT id, user_id FROM user_places WHERE share_token=? AND visibility='link' "
                         "AND deleted_at IS NULL", (token,)).fetchone()
    if not r:
        return None
    owner = users.public_profiles([r["user_id"]]).get(r["user_id"])
    entries = list_places(r["user_id"], [r["id"]], with_friends=False)
    if not owner or not entries or not users.find_by_username(owner["username"]):
        return None
    return {"owner": owner, "card": public_card(entries[0], with_rating=True)}


def _save_into(conn: sqlite3.Connection, viewer_id: int, shared_place_id: int, job_id: str, idx: int,
               from_user_id: int | None) -> str:
    """Thêm quán (dữ liệu lấy từ vị trí (job_id, idx)) vào thư viện của viewer. 'saved' | 'already'."""
    now = db.now()
    mine = conn.execute("SELECT id, deleted_at FROM user_places WHERE user_id=? AND shared_place_id=?",
                        (viewer_id, shared_place_id)).fetchone()
    if mine:
        if not mine["deleted_at"]:
            return "already"
        conn.execute("UPDATE user_places SET deleted_at=NULL, updated_at=? WHERE id=?", (now, mine["id"]))
        upid = mine["id"]
    else:
        upid = conn.execute("INSERT INTO user_places(user_id,shared_place_id,created_at,updated_at) VALUES(?,?,?,?)",
                            (viewer_id, shared_place_id, now, now)).lastrowid
    has_source = conn.execute("SELECT 1 FROM user_place_sources s JOIN user_videos v ON v.id=s.user_video_id "
                              "WHERE s.user_place_id=? AND v.deleted_at IS NULL LIMIT 1", (upid,)).fetchone()
    if not has_source:  # chưa có video nào của chính viewer: mượn nguồn của người chia sẻ
        conn.execute("INSERT OR REPLACE INTO user_place_borrowed(user_place_id,job_id,idx,from_user_id,created_at) "
                     "VALUES(?,?,?,?,?)", (upid, job_id, idx, from_user_id, now))
    return "saved"


def save_borrowed(viewer_id: int, owner_user_place_id: int) -> str | None:
    """Lưu quán của người khác vào thư viện của viewer (không cần video). Quyền xem do nơi gọi kiểm tra.
    Trả 'saved' | 'already' | None (quán không còn / chưa có nguồn)."""
    with db._lock, db.connect() as conn:
        o = conn.execute("SELECT user_id, shared_place_id FROM user_places WHERE id=? AND deleted_at IS NULL",
                         (owner_user_place_id,)).fetchone()
        if not o:
            return None
        src = conn.execute(
            "SELECT s.job_id, s.idx FROM user_place_sources s JOIN user_videos v ON v.id=s.user_video_id "
            "WHERE s.user_place_id=? AND v.deleted_at IS NULL ORDER BY v.updated_at DESC LIMIT 1",
            (owner_user_place_id,)).fetchone() or conn.execute(
            "SELECT job_id, idx FROM user_place_borrowed WHERE user_place_id=?", (owner_user_place_id,)).fetchone()
        if not src:
            return None
        return _save_into(conn, viewer_id, o["shared_place_id"], src["job_id"], src["idx"], o["user_id"])


# ---------- thẻ quán gửi trong chat: bản chụp lúc gửi ----------
def chat_snapshot(user_id: int, user_place_id: int, with_rating: bool) -> dict | None:
    """Bản chụp thẻ quán để gửi vào chat: {card, shared_place_id, job_id, index}. Không phụ thuộc việc người gửi
    sau này bỏ lưu quán. None nếu không phải quán đang lưu của user hoặc chưa có địa chỉ (chưa đủ thông tin chia sẻ)."""
    entries = list_places(user_id, [user_place_id], with_friends=False)
    if not entries:
        return None
    e = entries[0]
    with db.connect() as conn:
        sp = conn.execute("SELECT address FROM shared_places WHERE id=?", (e["shared_place_id"],)).fetchone()
    if not sp or not (sp["address"] or "").strip() or not e["sources"]:
        return None
    src = e["sources"][0]
    card = public_card(e, with_rating)
    card.pop("ref", None)  # id nội bộ của người gửi: người nhận không cần
    return {"card": card, "shared_place_id": e["shared_place_id"], "job_id": src["job_id"], "index": src["index"]}


def save_from_snapshot(viewer_id: int, snapshot: dict, from_user_id: int | None) -> str | None:
    """Lưu quán từ thẻ trong chat về thư viện của viewer. 'saved' | 'already' | None (dữ liệu không hợp lệ)."""
    try:
        sid, job_id, idx = int(snapshot["shared_place_id"]), str(snapshot["job_id"]), int(snapshot["index"])
    except (KeyError, TypeError, ValueError):
        return None
    with db._lock, db.connect() as conn:
        if not conn.execute("SELECT 1 FROM shared_places WHERE id=?", (sid,)).fetchone():
            return None
        return _save_into(conn, viewer_id, sid, job_id, idx, from_user_id)


# ---------- xoá tài khoản / xuất dữ liệu ----------
def delete_user_places(user_id: int) -> None:
    """Xoá hẳn quán đã lưu của user (quán dùng chung giữ lại: không chứa dữ liệu cá nhân)."""
    with db._lock, db.connect() as conn:
        conn.execute("DELETE FROM user_place_sources WHERE user_place_id IN "
                     "(SELECT id FROM user_places WHERE user_id=?)", (user_id,))
        conn.execute("DELETE FROM user_place_borrowed WHERE user_place_id IN "
                     "(SELECT id FROM user_places WHERE user_id=?)", (user_id,))
        # người khác đã lưu quán từ list của user này vẫn giữ bản của họ, chỉ bỏ liên kết tới user đã xoá
        conn.execute("UPDATE user_place_borrowed SET from_user_id=NULL WHERE from_user_id=?", (user_id,))
        conn.execute("DELETE FROM list_places WHERE user_place_id IN (SELECT id FROM user_places WHERE user_id=?)",
                     (user_id,))
        conn.execute("DELETE FROM user_places WHERE user_id=?", (user_id,))


def export_places(user_id: int) -> list[dict]:
    with db.connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT sp.name, sp.address, sp.district, sp.city, up.stars, up.comment, up.rated_at, "
            "up.visibility, up.created_at AS saved_at, up.deleted_at AS removed_at FROM user_places up "
            "JOIN shared_places sp ON sp.id=up.shared_place_id WHERE up.user_id=? ORDER BY up.id", (user_id,))]
