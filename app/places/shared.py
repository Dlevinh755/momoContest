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
            if not left:
                conn.execute("UPDATE user_places SET deleted_at=?, updated_at=? WHERE id=? AND deleted_at IS NULL",
                             (now, now, r["user_place_id"]))


# ---------- đọc ----------
def list_places(user_id: int) -> list[dict]:
    """Quán đã lưu của user, đã gộp qua các video. Dữ liệu chi tiết lấy từ video mới nhất còn trong thư viện."""
    with db.connect() as conn:
        ups = conn.execute(
            "SELECT up.id, up.shared_place_id, up.stars, up.comment, up.rated_at, up.created_at, up.updated_at, "
            "up.visibility, sp.name FROM user_places up JOIN shared_places sp ON sp.id=up.shared_place_id "
            "WHERE up.user_id=? AND up.deleted_at IS NULL", (user_id,)).fetchall()
        src = conn.execute(
            "SELECT s.user_place_id, s.job_id, s.idx, v.id AS item_id, v.url, v.updated_at "
            "FROM user_place_sources s JOIN user_videos v ON v.id=s.user_video_id "
            "WHERE v.user_id=? AND v.deleted_at IS NULL", (user_id,)).fetchall()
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
        if not srcs:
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
        if place is None:
            continue
        out.append({"id": up["id"], "shared_place_id": up["shared_place_id"], "place": json.loads(place.model_dump_json()),
                    "stars": up["stars"], "comment": up["comment"], "rated_at": up["rated_at"],
                    "saved_at": up["created_at"], "updated_at": srcs[0]["updated_at"], "sources": sources,
                    "visibility": up["visibility"], "effective_visibility": up["visibility"] or default_vis})
    _attach_friends(user_id, out)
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
        if (r["visibility"] or ("private" if r["user_id"] in hidden else "friends")) != "friends":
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


def set_visibility(user_id: int, user_place_id: int, visibility: str | None) -> bool:
    """Ghi đè mức hiển thị của một quán đã lưu (None = theo cài đặt chung của tài khoản)."""
    if visibility is not None and visibility not in social.VISIBILITIES:
        raise ValueError(f"visibility phải thuộc {list(social.VISIBILITIES)} hoặc null")
    with db._lock, db.connect() as conn:
        return bool(conn.execute(
            "UPDATE user_places SET visibility=?, updated_at=? WHERE id=? AND user_id=? AND deleted_at IS NULL",
            (visibility, db.now(), user_place_id, user_id)).rowcount)


# ---------- xoá tài khoản / xuất dữ liệu ----------
def delete_user_places(user_id: int) -> None:
    """Xoá hẳn quán đã lưu của user (quán dùng chung giữ lại: không chứa dữ liệu cá nhân)."""
    with db._lock, db.connect() as conn:
        conn.execute("DELETE FROM user_place_sources WHERE user_place_id IN "
                     "(SELECT id FROM user_places WHERE user_id=?)", (user_id,))
        conn.execute("DELETE FROM user_places WHERE user_id=?", (user_id,))


def export_places(user_id: int) -> list[dict]:
    with db.connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT sp.name, sp.address, sp.district, sp.city, up.stars, up.comment, up.rated_at, "
            "up.visibility, up.created_at AS saved_at, up.deleted_at AS removed_at FROM user_places up "
            "JOIN shared_places sp ON sp.id=up.shared_place_id WHERE up.user_id=? ORDER BY up.id", (user_id,))]
