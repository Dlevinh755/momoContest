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
from ..core.config import get_settings
from ..extraction import jobs
from ..accounts import users
from ..extraction.schema import Job, Place
from ..social import service as social
from . import resolver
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


def refresh_from_job(job_id: str) -> int:
    """Sau khi kết quả của job được cải thiện (chạy lại video): quán dùng chung trước đó chưa có địa chỉ thì điền địa chỉ
    mới đọc được (cần cho hiển thị sao của bạn bè và gợi ý, vốn chỉ lấy quán có địa chỉ). Chỉ ĐIỀN chỗ trống, không
    ghi đè địa chỉ đã có và không đổi tên (quán có thể được nhiều video / nhiều người cùng dùng). → số quán đã điền."""
    job = jobs.get_job(job_id)
    if not job or not job.result or job.result.provisional or job.status not in ("done", "partial"):
        return 0
    n = 0
    with db._lock, db.connect() as conn:
        for idx, p in enumerate(job.result.places):
            addr = p.resolved_address or p.address
            if not p.name or not (addr or "").strip():
                continue
            sid = _find_by_origin(conn, job_id, idx)
            row = conn.execute("SELECT address FROM shared_places WHERE id=?", (sid,)).fetchone() if sid else None
            if row is None or (row["address"] or "").strip():
                continue
            conn.execute("UPDATE shared_places SET address=?, district=COALESCE(district, ?), norm_district=?, "
                         "house_number=?, city=COALESCE(city, ?) WHERE id=?",
                         (addr, p.district, district_key(p), house_number(addr), p.city, sid))
            n += 1
    return n


def place_ids_for_job(user_id: int, job_id: str) -> list[int]:
    """Quán đang lưu của user đến từ video (job) này, theo thứ tự xuất hiện trong video."""
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT s.user_place_id, MIN(s.idx) AS first_idx FROM user_place_sources s "
            "JOIN user_videos v ON v.id=s.user_video_id JOIN user_places up ON up.id=s.user_place_id "
            "WHERE v.user_id=? AND s.job_id=? AND v.deleted_at IS NULL AND up.deleted_at IS NULL "
            "GROUP BY s.user_place_id ORDER BY first_idx, s.user_place_id", (user_id, job_id)).fetchall()
    return [r["user_place_id"] for r in rows]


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


# ---------- quán không có video (thêm tại chỗ / từ link Google Maps / sao chép từ người khác) ----------
MANUAL_ORIGINS = ("manual", "maps_link", "copied")
DEFAULT_MANUAL_NAME = "Quán chưa đặt tên"


def _clip(s: str | None, n: int) -> str | None:
    return (s or "").strip()[:n] or None


def _valid_pos(lat, lon) -> bool:
    return (isinstance(lat, (int, float)) and isinstance(lon, (int, float))
            and -90 <= lat <= 90 and -180 <= lon <= 180)


def create_manual(user_id: int, *, name: str | None = None, address: str | None = None, lat: float | None = None,
                  lon: float | None = None, note: str | None = None, origin: str = "manual",
                  source_url: str | None = None, address_source: str = "user", geo_source: str | None = None) -> int:
    """Lưu một quán không có video; trả id của `user_places`. Cần toạ độ hoặc địa chỉ (tên có thể để trống).
    Dữ liệu do người dùng cung cấp nên nằm riêng (user_place_manual), không giả làm kết quả AI."""
    name, address, note = _clip(name, 120), _clip(address, 250), _clip(note, 500)
    if (lat is None) != (lon is None) or (lat is not None and not _valid_pos(lat, lon)):
        raise ValueError("Toạ độ không hợp lệ.")
    if lat is None and not address:
        raise ValueError("Cần vị trí hoặc địa chỉ để lưu quán.")
    now = db.now()
    data = {"name": name, "address": address, "lat": lat, "lon": lon, "note": note, "source_url": source_url,
            "address_source": address_source if address else None,
            "geo_source": geo_source if lat is not None else None}   # 'osm' = toạ độ ước lượng tra từ địa chỉ
    shown = name or DEFAULT_MANUAL_NAME
    with db._lock, db.connect() as conn:
        # Quán thủ công luôn là quán dùng chung mới (không có quận để gộp an toàn): gộp nhầm nặng hơn tách đôi
        sid = conn.execute(
            "INSERT INTO shared_places(name,norm_name,address,district,norm_district,house_number,city,lat,lon,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (shown, norm(shown), address, None, "", house_number(address), None, lat, lon, now)).lastrowid
        upid = conn.execute("INSERT INTO user_places(user_id,shared_place_id,created_at,updated_at) VALUES(?,?,?,?)",
                            (user_id, sid, now, now)).lastrowid
        conn.execute("INSERT INTO user_place_manual(user_place_id,data,origin,from_user_id,created_at) VALUES(?,?,?,?,?)",
                     (upid, json.dumps(data, ensure_ascii=False), origin, None, now))
    return upid


def find_manual_by_source(user_id: int, source_url: str) -> int | None:
    """Quán đang lưu của user đã tạo từ đúng link Google Maps này (để dán lại không tạo bản trùng)."""
    with db.connect() as conn:
        r = conn.execute(
            "SELECT m.user_place_id FROM user_place_manual m JOIN user_places up ON up.id=m.user_place_id "
            "WHERE up.user_id=? AND up.deleted_at IS NULL AND m.origin='maps_link' "
            "AND json_extract(m.data, '$.source_url')=?", (user_id, source_url)).fetchone()
    return r["user_place_id"] if r else None


def update_manual(user_id: int, user_place_id: int, name: str | None, address: str | None, note: str | None) -> bool:
    """Sửa tên / địa chỉ / ghi chú của quán thêm thủ công; toạ độ giữ nguyên. None = không đổi, "" = xoá (ghi chú)."""
    with db._lock, db.connect() as conn:
        r = conn.execute(
            "SELECT m.data, up.shared_place_id FROM user_place_manual m JOIN user_places up ON up.id=m.user_place_id "
            "WHERE up.id=? AND up.user_id=? AND up.deleted_at IS NULL", (user_place_id, user_id)).fetchone()
        if not r:
            return False
        d = json.loads(r["data"])
        if name is not None and name.strip():
            d["name"] = _clip(name, 120)
        if address is not None and address.strip():
            d["address"], d["address_source"] = _clip(address, 250), "user"
        if note is not None:
            d["note"] = _clip(note, 500)
        now = db.now()
        conn.execute("UPDATE user_place_manual SET data=? WHERE user_place_id=?", (json.dumps(d, ensure_ascii=False), user_place_id))
        conn.execute("UPDATE user_places SET updated_at=? WHERE id=?", (now, user_place_id))
        # quán dùng chung chỉ được điền thêm địa chỉ còn trống (để bạn bè thấy được); không đổi dữ liệu người khác đang dùng
        if d.get("address"):
            conn.execute("UPDATE shared_places SET address=?, house_number=? WHERE id=? AND COALESCE(address,'')=''",
                         (d["address"], house_number(d["address"]), r["shared_place_id"]))
    return True


def fill_address_from_pos(user_id: int, user_place_id: int) -> bool:
    """Quán thêm tại chỗ / từ link Maps mà lúc tạo chưa tra được địa chỉ (OSM lỗi hoặc bị chặn tạm): thử tra lại từ
    toạ độ đã lưu để quán gửi được cho bạn bè. Chỉ điền khi địa chỉ còn trống; True nếu giờ đã có địa chỉ."""
    with db.connect() as conn:
        r = conn.execute(
            "SELECT m.data, up.shared_place_id FROM user_place_manual m JOIN user_places up ON up.id=m.user_place_id "
            "WHERE up.id=? AND up.user_id=? AND up.deleted_at IS NULL", (user_place_id, user_id)).fetchone()
    if not r:
        return False
    d = json.loads(r["data"])
    if (d.get("address") or "").strip():
        return True
    if d.get("lat") is None or d.get("lon") is None:
        return False
    address = _clip(resolver.reverse_geocode(d["lat"], d["lon"]), 250)
    if not address:
        return False
    with db._lock, db.connect() as conn:
        cur = json.loads(conn.execute("SELECT data FROM user_place_manual WHERE user_place_id=?",
                                      (user_place_id,)).fetchone()["data"])
        if (cur.get("address") or "").strip():      # người dùng vừa tự nhập trong lúc chờ: giữ bản của họ
            return True
        cur["address"], cur["address_source"] = address, "osm"
        conn.execute("UPDATE user_place_manual SET data=? WHERE user_place_id=?",
                     (json.dumps(cur, ensure_ascii=False), user_place_id))
        conn.execute("UPDATE user_places SET updated_at=? WHERE id=?", (db.now(), user_place_id))
        conn.execute("UPDATE shared_places SET address=?, house_number=? WHERE id=? AND COALESCE(address,'')=''",
                     (address, house_number(address), r["shared_place_id"]))
    return True


def is_shareable(entry: dict) -> bool:
    """Quán thêm tại chỗ chỉ có toạ độ (chưa có địa chỉ) thì chưa chia sẻ được; quán từ video giữ luật cũ."""
    if not entry.get("origin"):
        return True
    p = entry["place"]
    return bool((p.get("resolved_address") or p.get("address") or "").strip())


def _manual_copy(conn: sqlite3.Connection, viewer_id: int, shared_place_id: int, data: dict, from_user_id: int | None) -> str:
    """Người nhận lưu quán thêm thủ công của người khác: nhận một BẢN SAO dữ liệu (tên, địa chỉ, toạ độ), không kèm
    sao/ghi chú. 'saved' | 'already'."""
    now = db.now()
    mine = conn.execute("SELECT id, deleted_at FROM user_places WHERE user_id=? AND shared_place_id=?",
                        (viewer_id, shared_place_id)).fetchone()
    if mine and not mine["deleted_at"]:
        return "already"
    if mine:
        conn.execute("UPDATE user_places SET deleted_at=NULL, updated_at=? WHERE id=?", (now, mine["id"]))
        upid = mine["id"]
    else:
        upid = conn.execute("INSERT INTO user_places(user_id,shared_place_id,created_at,updated_at) VALUES(?,?,?,?)",
                            (viewer_id, shared_place_id, now, now)).lastrowid
    lat, lon = data.get("lat"), data.get("lon")
    clean = {"name": _clip(data.get("name") if isinstance(data.get("name"), str) else None, 120),
             "address": _clip(data.get("address") if isinstance(data.get("address"), str) else None, 250),
             "lat": lat if _valid_pos(lat, lon) else None, "lon": lon if _valid_pos(lat, lon) else None,
             "note": None, "source_url": None, "address_source": "user",
             "geo_source": "osm" if data.get("geo_source") == "osm" and _valid_pos(lat, lon) else None}
    conn.execute("INSERT OR REPLACE INTO user_place_manual(user_place_id,data,origin,from_user_id,created_at) VALUES(?,?,?,?,?)",
                 (upid, json.dumps(clean, ensure_ascii=False), "copied", from_user_id, now))
    return "saved"


# ---------- xác nhận / sửa quán (theo từng người) ----------
# Người dùng chọn lại chi nhánh hoặc sửa tên/địa chỉ: kết quả ghi đè lên dữ liệu của job CHỈ trong thư viện của họ
# (user_places.correction), không đổi shared_places hay quán của người khác.
_CORRECTION_FIELDS = ("name", "resolved_name", "address", "resolved_address", "district", "city", "lat", "lon",
                      "place_id", "maps_url")


def _clean_correction(c: dict | None, source: str) -> dict | None:
    """Chỉ giữ các trường được phép (dữ liệu nhận từ người khác hoặc từ DB không được mang trường lạ)."""
    if not isinstance(c, dict):
        return None
    out = {k: c[k] for k in _CORRECTION_FIELDS if k in c and (c[k] is None or isinstance(c[k], (str, int, float)))}
    out["source"] = source
    return out


def confirmation(raw: dict, correction: dict | None, confirmed_at: str | None) -> str:
    """'user' (bạn đã xác nhận/sửa) | 'friend' (lấy kèm lựa chọn của bạn bè) | 'auto' (đạt ngưỡng tin cậy)
    | 'unconfirmed' (chưa chắc: nên cho người dùng chọn lại chi nhánh). Cùng ngưỡng với pipeline.is_done."""
    if correction or confirmed_at:
        return "friend" if (correction or {}).get("source") == "friend" else "user"
    s = get_settings()
    need_place = s.resolver not in ("", "none", "off")
    ok = bool(raw.get("name")) and (raw.get("confidence") or 0) >= s.min_confidence and (
        not need_place or (bool(raw.get("place_id")) and (raw.get("match") or 0) >= s.min_match))
    return "auto" if ok else "unconfirmed"


def _own_entry(user_id: int, user_place_id: int) -> dict | None:
    entries = list_places(user_id, [user_place_id], with_friends=False)
    return entries[0] if entries else None


def correct_place(user_id: int, user_place_id: int, candidate_index: int | None = None,
                  name: str | None = None, address: str | None = None, note: str | None = None) -> bool:
    """Chọn một trong các ứng viên chi nhánh (candidate_index) hoặc sửa tay tên/địa chỉ; đánh dấu 'bạn đã xác nhận'.
    Quán thêm thủ công: sửa thẳng dữ liệu của nó (tên/địa chỉ/ghi chú), toạ độ giữ nguyên.
    False nếu không có quán; ValueError nếu dữ liệu không hợp lệ."""
    e = _own_entry(user_id, user_place_id)
    if not e:
        return False
    if e.get("origin"):
        if candidate_index is not None:
            raise ValueError("Quán này không có gợi ý chi nhánh.")
        if not ((name or "").strip() or (address or "").strip() or note is not None):
            raise ValueError("Nhập tên, địa chỉ hoặc ghi chú.")
        return update_manual(user_id, user_place_id, name, address, note)
    if candidate_index is not None:
        cands = e["place"].get("candidates") or []
        if not 0 <= candidate_index < len(cands):
            raise ValueError("Không có chi nhánh này trong danh sách gợi ý.")
        c = cands[candidate_index]
        corr = {"name": c.get("name") or e["place"].get("name"), "resolved_name": c.get("name"),
                "address": c.get("address"), "resolved_address": c.get("address"), "district": None, "city": None,
                "lat": c.get("lat"), "lon": c.get("lon"), "place_id": c.get("place_id"), "maps_url": c.get("maps_url")}
    else:
        name, address = (name or "").strip()[:120], (address or "").strip()[:250]
        if not name and not address:
            raise ValueError("Nhập tên hoặc địa chỉ quán.")
        corr = {}
        if name:
            corr.update(name=name, resolved_name=name)
        if address:  # địa chỉ mới thì vị trí cũ không còn đúng: bỏ để bản đồ tìm lại theo tên + địa chỉ
            corr.update(address=address, resolved_address=address, district=None, city=None, lat=None, lon=None,
                        place_id=None, maps_url=None)
    return _store_correction(user_id, user_place_id, _clean_correction(corr, "self"))


def confirm_place(user_id: int, user_place_id: int) -> bool:
    """Giữ nguyên dữ liệu của AI nhưng đánh dấu bạn đã kiểm tra."""
    e = _own_entry(user_id, user_place_id)
    if not e:
        return False
    if e.get("origin"):   # quán do chính người dùng nhập: không có kết quả AI để xác nhận
        return True
    return _store_correction(user_id, user_place_id, e["correction"] or {"source": "self"})


def clear_correction(user_id: int, user_place_id: int) -> bool:
    """Bỏ lựa chọn của bạn, quay về dữ liệu của AI (và trạng thái tự đánh giá)."""
    now = db.now()
    with db._lock, db.connect() as conn:
        return bool(conn.execute(
            "UPDATE user_places SET correction=NULL, confirmed_at=NULL, updated_at=? "
            "WHERE id=? AND user_id=? AND deleted_at IS NULL", (now, user_place_id, user_id)).rowcount)


def _store_correction(user_id: int, user_place_id: int, corr: dict) -> bool:
    now = db.now()
    with db._lock, db.connect() as conn:
        return bool(conn.execute(
            "UPDATE user_places SET correction=?, confirmed_at=?, updated_at=? "
            "WHERE id=? AND user_id=? AND deleted_at IS NULL",
            (json.dumps(corr, ensure_ascii=False), now, now, user_place_id, user_id)).rowcount)


# ---------- vị trí trên bản đồ ----------
# precision: "exact" = toạ độ từ resolver (place_id), GPS, link Google Maps hoặc chi nhánh người dùng đã chọn;
#            "approx" = ước lượng tra từ địa chỉ bằng OSM (có thể lệch cả khu phố): bản đồ vẽ khác và nói rõ.
LOCATE_BATCH = 8   # số quán tra mỗi lần gọi (Nominatim công cộng: 1 request/giây)


def in_vietnam(lat: float, lon: float) -> bool:
    """Kết quả tra địa chỉ nằm ngoài Việt Nam thì bỏ (thị trường của app; tránh ghim nhầm sang nước khác)."""
    return 8.0 <= lat <= 23.8 and 102.0 <= lon <= 110.0


def geo_query(place: dict) -> str | None:
    """Chuỗi địa chỉ dùng để tra toạ độ; None nếu chưa có địa chỉ."""
    addr = (place.get("resolved_address") or place.get("address") or "").strip()
    if not addr:
        return None
    extra = [x.strip() for x in (place.get("district"), place.get("city")) if x and x.strip()
             and x.strip().lower() not in addr.lower()]
    return ", ".join([addr, *extra])


def _geo_of(place: dict, origin: str | None, mdata: dict | None, row) -> tuple[dict | None, bool, bool]:
    """(geo, đã thử mà không ra, còn tra được) của một quán đã gộp mọi lựa chọn của người dùng."""
    lat, lon = place.get("lat"), place.get("lon")
    if _valid_pos(lat, lon):
        approx = bool(origin and mdata and mdata.get("geo_source") == "osm")
        return {"lat": lat, "lon": lon, "precision": "approx" if approx else "exact"}, False, False
    query = geo_query(place)
    if not query:
        return None, False, False
    if row is not None and row["address_key"] == norm(query):   # kết quả cũ chỉ đúng với địa chỉ cũ
        if _valid_pos(row["lat"], row["lon"]):
            return {"lat": row["lat"], "lon": row["lon"], "precision": "approx"}, False, False
        return None, True, False
    return None, False, True


def locate_missing(user_id: int, limit: int = LOCATE_BATCH) -> dict:
    """Tra toạ độ ước lượng (OSM) cho các quán có địa chỉ nhưng chưa có toạ độ. Chỉ tra tối đa `limit` quán mỗi lần.
    Trả {located, missed, remaining}. Quán OSM không tìm ra được ghi nhận (không tự thử lại với cùng địa chỉ)."""
    todo = [e for e in list_places(user_id, with_friends=False) if e["locatable"]]
    batch = todo[:limit]
    located = missed = 0
    for e in batch:                       # gọi mạng ngoài khoá DB (mỗi lần có thể mất ~1 giây)
        query = geo_query(e["place"])
        pos = resolver.geocode_address(query)
        ok = bool(pos) and in_vietnam(*pos)
        with db._lock, db.connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO user_place_geo(user_place_id,lat,lon,address_key,source,created_at) "
                "VALUES(?,?,?,?,?,?)", (e["id"], pos[0] if ok else None, pos[1] if ok else None, norm(query), "osm", db.now()))
        located, missed = located + ok, missed + (not ok)
    return {"located": located, "missed": missed, "remaining": len(todo) - len(batch)}


# ---------- đọc ----------
def _thumb(result, idx: int) -> str | None:
    """Ảnh của quán thứ idx: ảnh khung hình riêng (video nhiều quán, xem extraction/place_images) nếu có, không thì
    ảnh bìa của cả video."""
    return (result.places[idx].image if 0 <= idx < len(result.places) else None) or result.thumbnail


def list_places(user_id: int, ids: list[int] | None = None, with_friends: bool = True) -> list[dict]:
    """Quán đã lưu của user, đã gộp qua các video. Dữ liệu chi tiết lấy từ video mới nhất còn trong thư viện;
    quán lưu từ list/link của người khác (không có video riêng) lấy từ nguồn của người chia sẻ."""
    id_filter = f" AND up.id IN ({','.join('?' * len(ids))})" if ids is not None else ""
    if ids is not None and not ids:
        return []
    with db.connect() as conn:
        ups = conn.execute(
            "SELECT up.id, up.shared_place_id, up.stars, up.comment, up.rated_at, up.created_at, up.updated_at, "
            "up.visibility, up.share_token, up.correction, up.confirmed_at, sp.name FROM user_places up "
            "JOIN shared_places sp ON sp.id=up.shared_place_id "
            "WHERE up.user_id=? AND up.deleted_at IS NULL" + id_filter, [user_id, *(ids or [])]).fetchall()
        src = conn.execute(
            "SELECT s.user_place_id, s.job_id, s.idx, v.id AS item_id, v.url, v.updated_at "
            "FROM user_place_sources s JOIN user_videos v ON v.id=s.user_video_id "
            "WHERE v.user_id=? AND v.deleted_at IS NULL", (user_id,)).fetchall()
        borrowed = {r["user_place_id"]: r for r in conn.execute(
            "SELECT b.user_place_id, b.job_id, b.idx, b.from_user_id FROM user_place_borrowed b "
            "JOIN user_places up ON up.id=b.user_place_id WHERE up.user_id=?", (user_id,))}
        manual = {r["user_place_id"]: r for r in conn.execute(
            "SELECT m.user_place_id, m.data, m.origin, m.from_user_id FROM user_place_manual m "
            "JOIN user_places up ON up.id=m.user_place_id WHERE up.user_id=?", (user_id,))}
        geo_rows = {r["user_place_id"]: r for r in conn.execute(
            "SELECT g.user_place_id, g.lat, g.lon, g.address_key FROM user_place_geo g "
            "JOIN user_places up ON up.id=g.user_place_id WHERE up.user_id=?", (user_id,))}
    from_profiles = users.public_profiles([x["from_user_id"] for x in [*borrowed.values(), *manual.values()]
                                           if x["from_user_id"]])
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
        man = manual.get(up["id"])
        if not srcs and not bor and not man:
            continue
        sources, place = [], None
        for s in srcs:
            j = job(s["job_id"])
            if not j or not j.result or s["idx"] >= len(j.result.places):
                continue
            if place is None:
                place = j.result.places[s["idx"]]
            sources.append({"item_id": s["item_id"], "job_id": s["job_id"], "index": s["idx"], "url": s["url"],
                            "title": j.result.title, "thumbnail": _thumb(j.result, s["idx"]),
                            "platform": j.result.platform, "status": j.status, "needs_review": j.result.needs_review,
                            "saved_at": s["updated_at"]})
        if place is None and bor:  # chỉ có nguồn mượn: dùng vị trí (job_id, idx) của người chia sẻ
            j = job(bor["job_id"])
            if j and j.result and bor["idx"] < len(j.result.places):
                place = j.result.places[bor["idx"]]
                sources.append({"item_id": None, "job_id": bor["job_id"], "index": bor["idx"], "url": j.url,
                                "title": j.result.title, "thumbnail": _thumb(j.result, bor["idx"]),
                                "platform": j.result.platform, "status": j.status, "needs_review": j.result.needs_review,
                                "saved_at": up["created_at"]})
        mdata = json.loads(man["data"]) if man else None
        if place is None and mdata is not None:  # quán không có video: dữ liệu do người dùng nhập, không phải của AI
            place = Place(name=mdata.get("name") or DEFAULT_MANUAL_NAME, address=mdata.get("address"),
                          resolved_address=mdata.get("address"), lat=mdata.get("lat"), lon=mdata.get("lon"),
                          maps_url=mdata.get("source_url") if man["origin"] == "maps_link" else None)
        if place is None:
            continue
        data = json.loads(place.model_dump_json())
        corr = json.loads(up["correction"]) if up["correction"] else None
        state = "manual" if mdata is not None else confirmation(data, corr, up["confirmed_at"])  # trên dữ liệu gốc của AI
        if corr:
            data.update({k: corr[k] for k in _CORRECTION_FIELDS if k in corr})
        geo, tried, locatable = _geo_of(data, man["origin"] if man else None, mdata, geo_rows.get(up["id"]))
        out.append({"id": up["id"], "shared_place_id": up["shared_place_id"], "place": data,
                    "geo": geo, "geo_tried": tried, "locatable": locatable,
                    "confirmation": state, "correction": corr, "confirmed_at": up["confirmed_at"],
                    "origin": man["origin"] if man else None, "note": mdata.get("note") if mdata else None,
                    "source_url": mdata.get("source_url") if mdata else None,
                    "stars": up["stars"], "comment": up["comment"], "rated_at": up["rated_at"],
                    "saved_at": up["created_at"], "updated_at": srcs[0]["updated_at"] if srcs else up["updated_at"],
                    "sources": sources, "visibility": up["visibility"],
                    "effective_visibility": up["visibility"] or default_vis, "share_token": up["share_token"],
                    "saved_from": (from_profiles.get(bor["from_user_id"]) if bor and not srcs else None)
                    or (from_profiles.get(man["from_user_id"]) if man and man["origin"] == "copied" else None)})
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
            "source": {"url": src["url"], "title": src["title"], "thumbnail": src["thumbnail"],
                       "platform": src.get("platform")} if src else None}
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
    if not owner or not entries or not users.find_by_username(owner["username"]) or not is_shareable(entries[0]):
        return None
    return {"owner": owner, "card": public_card(entries[0], with_rating=True)}


def _save_into(conn: sqlite3.Connection, viewer_id: int, shared_place_id: int, job_id: str, idx: int,
               from_user_id: int | None, correction: dict | None = None) -> str:
    """Thêm quán (dữ liệu lấy từ vị trí (job_id, idx)) vào thư viện của viewer. 'saved' | 'already'.
    `correction`: chi nhánh/tên/địa chỉ người chia sẻ đã chọn; viewer mượn nguồn thì nhận kèm để thấy đúng chi nhánh."""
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
        corr = _clean_correction(correction, "friend") if correction else None
        if corr:
            conn.execute("UPDATE user_places SET correction=? WHERE id=? AND correction IS NULL",
                         (json.dumps(corr, ensure_ascii=False), upid))
    return "saved"


def save_borrowed(viewer_id: int, owner_user_place_id: int) -> str | None:
    """Lưu quán của người khác vào thư viện của viewer (không cần video). Quyền xem do nơi gọi kiểm tra.
    Trả 'saved' | 'already' | None (quán không còn / chưa có nguồn)."""
    with db._lock, db.connect() as conn:
        o = conn.execute("SELECT user_id, shared_place_id, correction FROM user_places WHERE id=? AND deleted_at IS NULL",
                         (owner_user_place_id,)).fetchone()
        if not o:
            return None
        src = conn.execute(
            "SELECT s.job_id, s.idx FROM user_place_sources s JOIN user_videos v ON v.id=s.user_video_id "
            "WHERE s.user_place_id=? AND v.deleted_at IS NULL ORDER BY v.updated_at DESC LIMIT 1",
            (owner_user_place_id,)).fetchone() or conn.execute(
            "SELECT job_id, idx FROM user_place_borrowed WHERE user_place_id=?", (owner_user_place_id,)).fetchone()
        if not src:
            man = conn.execute("SELECT data FROM user_place_manual WHERE user_place_id=?", (owner_user_place_id,)).fetchone()
            if not man:
                return None
            md = json.loads(man["data"])
            if not (md.get("address") or "").strip():   # chỉ có toạ độ: chưa chia sẻ được
                return None
            return _manual_copy(conn, viewer_id, o["shared_place_id"], md, o["user_id"])
        corr = json.loads(o["correction"]) if o["correction"] else None
        return _save_into(conn, viewer_id, o["shared_place_id"], src["job_id"], src["idx"], o["user_id"], corr)


# ---------- thẻ quán gửi trong chat: bản chụp lúc gửi ----------
def chat_snapshot(user_id: int, user_place_id: int, with_rating: bool) -> dict | None:
    """Bản chụp thẻ quán để gửi vào chat: {card, shared_place_id, job_id, index, correction?}. Không phụ thuộc việc
    người gửi sau này bỏ lưu quán. None nếu không phải quán đang lưu của user hoặc chưa có địa chỉ (chưa đủ thông tin
    chia sẻ). Địa chỉ tính trên dữ liệu đã gộp lựa chọn của người gửi."""
    e = _own_entry(user_id, user_place_id)
    if not e:
        return None
    p = e["place"]
    if not (p.get("resolved_address") or p.get("address") or "").strip() or not (e["sources"] or e.get("origin")):
        return None
    src = e["sources"][0] if e["sources"] else None
    card = public_card(e, with_rating)
    card.pop("ref", None)  # id nội bộ của người gửi: người nhận không cần
    snap = {"card": card, "shared_place_id": e["shared_place_id"], "job_id": src["job_id"] if src else None,
            "index": src["index"] if src else None}
    if e.get("origin"):   # quán không có video: người nhận lưu bản sao dữ liệu này (không có nguồn video để mượn)
        snap["manual"] = {"name": p.get("name"), "address": p.get("resolved_address") or p.get("address"),
                          "lat": p.get("lat"), "lon": p.get("lon"),
                          "geo_source": "osm" if (e.get("geo") or {}).get("precision") == "approx" else None}
    if e["correction"]:
        snap["correction"] = {k: e["correction"][k] for k in _CORRECTION_FIELDS if k in e["correction"]}
    return snap


def save_from_snapshot(viewer_id: int, snapshot: dict, from_user_id: int | None) -> str | None:
    """Lưu quán từ thẻ trong chat về thư viện của viewer. 'saved' | 'already' | None (dữ liệu không hợp lệ)."""
    try:
        sid = int(snapshot["shared_place_id"])
        manual = snapshot.get("manual")
        job_id, idx = (None, None) if manual else (str(snapshot["job_id"]), int(snapshot["index"]))
    except (KeyError, TypeError, ValueError):
        return None
    if manual is not None and not isinstance(manual, dict):
        return None
    with db._lock, db.connect() as conn:
        if not conn.execute("SELECT 1 FROM shared_places WHERE id=?", (sid,)).fetchone():
            return None
        if manual:
            return _manual_copy(conn, viewer_id, sid, manual, from_user_id)
        return _save_into(conn, viewer_id, sid, job_id, idx, from_user_id, snapshot.get("correction"))


# ---------- xoá tài khoản / xuất dữ liệu ----------
def purge_job_sources(job_ids: list[str], dry_run: bool = False) -> dict:
    """Gỡ mọi liên kết quán ↔ các job này (nguồn video và nguồn 'mượn' từ người khác). Quán đã lưu mà không còn
    nguồn nào khác (không video khác, không mượn, không phải quán thêm tay) bị xoá hẳn kèm rating / comment / list.
    dry_run chỉ đếm (giao dịch bị huỷ)."""
    out = {"sources": 0, "places": 0, "places_rated": 0}
    ids = list(job_ids)
    if not ids:
        return out
    with db._lock:
        conn = db.connect()
        try:
            candidates: set[int] = set()
            for chunk in db.chunks(ids):
                q = ",".join("?" * len(chunk))
                candidates.update(r[0] for r in conn.execute(
                    f"SELECT user_place_id FROM user_place_sources WHERE job_id IN ({q})", chunk))
                candidates.update(r[0] for r in conn.execute(
                    f"SELECT user_place_id FROM user_place_borrowed WHERE job_id IN ({q})", chunk))
                out["sources"] += conn.execute(f"DELETE FROM user_place_sources WHERE job_id IN ({q})", chunk).rowcount
                conn.execute(f"DELETE FROM user_place_borrowed WHERE job_id IN ({q})", chunk)
            for upid in candidates:
                still_backed = conn.execute(
                    "SELECT 1 FROM user_place_sources WHERE user_place_id=? "
                    "UNION ALL SELECT 1 FROM user_place_borrowed WHERE user_place_id=? "
                    "UNION ALL SELECT 1 FROM user_place_manual WHERE user_place_id=? LIMIT 1",
                    (upid, upid, upid)).fetchone()
                if still_backed:
                    continue
                if conn.execute("SELECT 1 FROM user_places WHERE id=? AND (stars IS NOT NULL OR comment IS NOT NULL)",
                                (upid,)).fetchone():
                    out["places_rated"] += 1
                for table in ("list_places", "user_place_geo"):
                    conn.execute(f"DELETE FROM {table} WHERE user_place_id=?", (upid,))
                out["places"] += conn.execute("DELETE FROM user_places WHERE id=?", (upid,)).rowcount
            conn.rollback() if dry_run else conn.commit()
        finally:
            conn.close()
    return out


def delete_user_places(user_id: int) -> None:
    """Xoá hẳn quán đã lưu của user (quán dùng chung giữ lại: không chứa dữ liệu cá nhân)."""
    with db._lock, db.connect() as conn:
        conn.execute("DELETE FROM user_place_sources WHERE user_place_id IN "
                     "(SELECT id FROM user_places WHERE user_id=?)", (user_id,))
        conn.execute("DELETE FROM user_place_borrowed WHERE user_place_id IN "
                     "(SELECT id FROM user_places WHERE user_id=?)", (user_id,))
        # người khác đã lưu quán từ list của user này vẫn giữ bản của họ, chỉ bỏ liên kết tới user đã xoá
        conn.execute("UPDATE user_place_borrowed SET from_user_id=NULL WHERE from_user_id=?", (user_id,))
        conn.execute("DELETE FROM user_place_manual WHERE user_place_id IN (SELECT id FROM user_places WHERE user_id=?)",
                     (user_id,))
        conn.execute("DELETE FROM user_place_geo WHERE user_place_id IN (SELECT id FROM user_places WHERE user_id=?)",
                     (user_id,))
        conn.execute("UPDATE user_place_manual SET from_user_id=NULL WHERE from_user_id=?", (user_id,))
        conn.execute("DELETE FROM list_places WHERE user_place_id IN (SELECT id FROM user_places WHERE user_id=?)",
                     (user_id,))
        conn.execute("DELETE FROM user_places WHERE user_id=?", (user_id,))


def export_places(user_id: int) -> list[dict]:
    with db.connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT sp.name, sp.address, sp.district, sp.city, up.stars, up.comment, up.rated_at, "
            "up.visibility, up.created_at AS saved_at, up.deleted_at AS removed_at, "
            "m.origin AS added_via, m.data AS manual_data FROM user_places up "
            "JOIN shared_places sp ON sp.id=up.shared_place_id "
            "LEFT JOIN user_place_manual m ON m.user_place_id=up.id WHERE up.user_id=? ORDER BY up.id", (user_id,))]
