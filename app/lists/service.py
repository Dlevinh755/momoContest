"""List quán: tạo, sắp xếp, chia sẻ (riêng tư / bạn bè / ai có link) và lưu về thư viện của người khác.

Quy tắc:
- List chỉ chứa quán chủ list đang lưu. Chia sẻ list là chia sẻ chủ động: người xem thấy các quán trong list dù
  từng quán đang ở mức hiển thị nào. Ghi chú riêng thì không bao giờ lộ; sao/nhận xét chỉ khi list bật show_ratings.
- 'friends' = bạn bè của chủ list xem được; 'link' = bạn bè + ai có link bí mật xem được (đổi link thì link cũ chết).
"""
import secrets
import sqlite3

from ..accounts import users
from ..core import db
from ..core.events import log_event
from ..places import shared
from ..social import service as social

MAX_LISTS = 50
MAX_PLACES = 200
VISIBILITIES = ("private", "friends", "link")
NOT_FOUND = "Không tìm thấy danh sách"


class ListError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _token() -> str:
    return secrets.token_urlsafe(16)


# ---------- truy vấn cơ bản ----------
def _own(conn: sqlite3.Connection, user_id: int, list_id: int) -> sqlite3.Row:
    r = conn.execute("SELECT * FROM lists WHERE id=? AND user_id=? AND deleted_at IS NULL", (list_id, user_id)).fetchone()
    if not r:
        raise ListError(404, NOT_FOUND)
    return r


def _members(list_id: int) -> list[int]:
    with db.connect() as conn:
        return [r[0] for r in conn.execute("SELECT user_place_id FROM list_places WHERE list_id=? ORDER BY position",
                                           (list_id,))]


def _visible_entries(owner_id: int, list_id: int) -> list[dict]:
    """Các quán trong list mà chủ list còn đang lưu, theo thứ tự thêm vào."""
    ids = _members(list_id)
    by_id = {e["id"]: e for e in shared.list_places(owner_id, ids, with_friends=False)}
    return [by_id[i] for i in ids if i in by_id]


def _summary(row: sqlite3.Row, count: int, owner: bool) -> dict:
    out = {"id": row["id"], "name": row["name"], "description": row["description"], "count": count,
           "show_ratings": bool(row["show_ratings"]), "updated_at": row["updated_at"]}
    if owner:
        out.update(visibility=row["visibility"], share_token=row["share_token"])
    return out


# ---------- chủ list ----------
def create_list(user_id: int, name: str, description: str | None = None) -> dict:
    name = (name or "").strip()
    if not 1 <= len(name) <= 80:
        raise ListError(400, "Tên danh sách 1–80 ký tự.")
    now = db.now()
    with db._lock, db.connect() as conn:
        if conn.execute("SELECT COUNT(*) FROM lists WHERE user_id=? AND deleted_at IS NULL", (user_id,)).fetchone()[0] >= MAX_LISTS:
            raise ListError(409, f"Mỗi người tối đa {MAX_LISTS} danh sách.")
        lid = conn.execute("INSERT INTO lists(user_id,name,description,created_at,updated_at) VALUES(?,?,?,?,?)",
                           (user_id, name, (description or "").strip()[:300] or None, now, now)).lastrowid
        row = conn.execute("SELECT * FROM lists WHERE id=?", (lid,)).fetchone()
    log_event(user_id, "list_created", data={"list_id": lid})
    return {**_summary(row, 0, True), "place_ids": []}


def my_lists(user_id: int) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM lists WHERE user_id=? AND deleted_at IS NULL ORDER BY updated_at DESC",
                            (user_id,)).fetchall()
        members = conn.execute(
            "SELECT lp.list_id, lp.user_place_id FROM list_places lp JOIN lists l ON l.id=lp.list_id "
            "WHERE l.user_id=? AND l.deleted_at IS NULL ORDER BY lp.position", (user_id,)).fetchall()
    live = {e["id"] for e in shared.list_places(user_id, with_friends=False)} if rows else set()
    by_list: dict[int, list[int]] = {}
    for m in members:
        if m["user_place_id"] in live:
            by_list.setdefault(m["list_id"], []).append(m["user_place_id"])
    return [{**_summary(r, len(by_list.get(r["id"], [])), True), "place_ids": by_list.get(r["id"], [])} for r in rows]


def update_list(user_id: int, list_id: int, *, name: str | None = None, description: str | None = None,
                visibility: str | None = None, show_ratings: bool | None = None, clear_description: bool = False) -> dict:
    with db._lock, db.connect() as conn:
        row = _own(conn, user_id, list_id)
        sets, args = [], []
        if name is not None:
            name = name.strip()
            if not 1 <= len(name) <= 80:
                raise ListError(400, "Tên danh sách 1–80 ký tự.")
            sets.append("name=?"), args.append(name)
        if description is not None or clear_description:
            sets.append("description=?"), args.append((description or "").strip()[:300] or None)
        if show_ratings is not None:
            sets.append("show_ratings=?"), args.append(int(show_ratings))
        if visibility is not None:
            if visibility not in VISIBILITIES:
                raise ListError(400, f"visibility phải thuộc {list(VISIBILITIES)}")
            sets.append("visibility=?"), args.append(visibility)
            sets.append("share_token=?"), args.append((row["share_token"] or _token()) if visibility == "link" else None)
        if sets:
            conn.execute(f"UPDATE lists SET {', '.join(sets)}, updated_at=? WHERE id=?", [*args, db.now(), list_id])
        row = conn.execute("SELECT * FROM lists WHERE id=?", (list_id,)).fetchone()
    if visibility is not None:
        log_event(user_id, "list_visibility_set", data={"list_id": list_id, "visibility": visibility})
    ids = [e["id"] for e in _visible_entries(user_id, list_id)]
    return {**_summary(row, len(ids), True), "place_ids": ids}


def regenerate_token(user_id: int, list_id: int) -> str:
    token = _token()
    with db._lock, db.connect() as conn:
        if _own(conn, user_id, list_id)["visibility"] != "link":
            raise ListError(409, "Danh sách chưa bật chia sẻ bằng link.")
        conn.execute("UPDATE lists SET share_token=?, updated_at=? WHERE id=?", (token, db.now(), list_id))
    return token


def delete_list(user_id: int, list_id: int) -> None:
    with db._lock, db.connect() as conn:
        _own(conn, user_id, list_id)
        conn.execute("UPDATE lists SET deleted_at=?, share_token=NULL WHERE id=?", (db.now(), list_id))
    log_event(user_id, "list_deleted", data={"list_id": list_id})


def add_places(user_id: int, list_id: int, place_ids: list[int]) -> int:
    ids = list(dict.fromkeys(place_ids))
    mine = shared.owned_ids(user_id, ids)
    if len(mine) != len(ids):
        raise ListError(404, "Có quán không thuộc thư viện của bạn.")
    added = 0
    now = db.now()
    with db._lock, db.connect() as conn:
        _own(conn, user_id, list_id)
        have = {r[0] for r in conn.execute("SELECT user_place_id FROM list_places WHERE list_id=?", (list_id,))}
        new = [i for i in ids if i not in have]
        if len(have) + len(new) > MAX_PLACES:
            raise ListError(409, f"Mỗi danh sách tối đa {MAX_PLACES} quán.")
        pos = conn.execute("SELECT COALESCE(MAX(position),0) FROM list_places WHERE list_id=?", (list_id,)).fetchone()[0]
        for i in new:
            pos += 1
            conn.execute("INSERT INTO list_places(list_id,user_place_id,position,added_at) VALUES(?,?,?,?)",
                         (list_id, i, pos, now))
            added += 1
        if added:
            conn.execute("UPDATE lists SET updated_at=? WHERE id=?", (now, list_id))
    return added


def remove_place(user_id: int, list_id: int, place_id: int) -> None:
    with db._lock, db.connect() as conn:
        _own(conn, user_id, list_id)
        conn.execute("DELETE FROM list_places WHERE list_id=? AND user_place_id=?", (list_id, place_id))
        conn.execute("UPDATE lists SET updated_at=? WHERE id=?", (db.now(), list_id))


# ---------- xem ----------
def _payload(row: sqlite3.Row, viewer_is_owner: bool) -> dict:
    owner = users.public_profiles([row["user_id"]]).get(row["user_id"])
    entries = _visible_entries(row["user_id"], row["id"])
    if not viewer_is_owner:  # quán thêm tại chỗ chỉ có toạ độ (chưa có địa chỉ) vẫn riêng tư
        entries = [e for e in entries if shared.is_shareable(e)]
    with_rating = viewer_is_owner or bool(row["show_ratings"])
    return {"list": {**_summary(row, len(entries), viewer_is_owner), "owner": owner},
            "places": [shared.public_card(e, with_rating) for e in entries]}


def _can_view(row: sqlite3.Row, viewer_id: int) -> bool:
    if row["user_id"] == viewer_id:
        return True
    return row["visibility"] in ("friends", "link") and social.are_friends(row["user_id"], viewer_id)


def _row(list_id: int) -> sqlite3.Row | None:
    with db.connect() as conn:
        return conn.execute("SELECT * FROM lists WHERE id=? AND deleted_at IS NULL", (list_id,)).fetchone()


def _row_by_token(token: str) -> sqlite3.Row | None:
    if not token:
        return None
    with db.connect() as conn:
        r = conn.execute("SELECT * FROM lists WHERE share_token=? AND visibility='link' AND deleted_at IS NULL",
                         (token,)).fetchone()
    if r and users.find_by_username((users.public_profiles([r["user_id"]]).get(r["user_id"]) or {}).get("username", "")):
        return r
    return None


def view_list(viewer_id: int, list_id: int) -> dict:
    row = _row(list_id)
    if not row or not _can_view(row, viewer_id):
        raise ListError(404, NOT_FOUND)
    return _payload(row, row["user_id"] == viewer_id)


def view_by_token(token: str) -> dict | None:
    row = _row_by_token(token)
    return _payload(row, False) if row else None


def friend_lists(viewer_id: int, friend_id: int) -> list[dict]:
    if not social.are_friends(viewer_id, friend_id):
        raise ListError(404, NOT_FOUND)
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM lists WHERE user_id=? AND deleted_at IS NULL AND visibility IN "
                            "('friends','link') ORDER BY updated_at DESC", (friend_id,)).fetchall()
    return [_summary(r, len(_visible_entries(friend_id, r["id"])), False) for r in rows]


# ---------- lưu về thư viện của mình ----------
def save_from(viewer_id: int, *, list_id: int | None = None, list_token: str | None = None,
              place_token: str | None = None, place_ids: list[int] | None = None) -> dict:
    """Lưu quán (hoặc cả list) của người khác. Trả {"saved": n, "already": m}."""
    if place_token:
        found = shared.public_place(place_token)
        if not found:
            raise ListError(404, "Link không hợp lệ hoặc đã bị tắt.")
        if found["owner"]["id"] == viewer_id:
            raise ListError(400, "Đây là quán của chính bạn.")
        targets = [found["card"]["ref"]]
        source = {"place_token": True}
    else:
        row = _row(list_id) if list_id else _row_by_token(list_token or "")
        if not row or (list_id and not _can_view(row, viewer_id)):
            raise ListError(404, NOT_FOUND)
        if row["user_id"] == viewer_id:
            raise ListError(400, "Đây là danh sách của chính bạn.")
        allowed = [e["id"] for e in _visible_entries(row["user_id"], row["id"])]
        targets = allowed if place_ids is None else [i for i in dict.fromkeys(place_ids) if i in set(allowed)]
        source = {"list_id": row["id"]}
    result = {"saved": 0, "already": 0}
    for t in targets:
        outcome = shared.save_borrowed(viewer_id, t)  # 'saved' | 'already' | None (quán không còn)
        if outcome:
            result[outcome] += 1
    log_event(viewer_id, "shared_places_saved", data={**source, **result})
    return result


# ---------- xoá tài khoản / xuất dữ liệu ----------
def delete_user_data(user_id: int) -> None:
    with db._lock, db.connect() as conn:
        conn.execute("DELETE FROM list_places WHERE list_id IN (SELECT id FROM lists WHERE user_id=?)", (user_id,))
        conn.execute("DELETE FROM lists WHERE user_id=?", (user_id,))


def export_data(user_id: int) -> list[dict]:
    out = []
    for lst in my_lists(user_id):
        names = [c["place"]["name"] for c in _payload(_row(lst["id"]), True)["places"]]
        out.append({"name": lst["name"], "description": lst["description"], "visibility": lst["visibility"],
                    "show_ratings": lst["show_ratings"], "places": names})
    return out
