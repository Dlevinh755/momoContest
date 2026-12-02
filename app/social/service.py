"""Bạn bè hai chiều, lời mời, chặn, báo cáo, link mời cá nhân và cài đặt riêng tư.

Quy tắc:
- Bạn bè lưu một dòng mỗi cặp (user_a < user_b). Chặn xoá bạn bè và lời mời, và hai người không còn tìm thấy nhau.
- Người bị chặn/không tồn tại đều trả cùng một lỗi "không tìm thấy" để không lộ ai đã chặn mình.
- Link mời là mã cá nhân, đổi được; dùng mã thì thành bạn ngay (người chia sẻ link đã đồng ý trước).
"""
import secrets
import sqlite3

from ..accounts import users
from ..core import db
from ..core.events import count_today, log_event

MAX_FRIENDS = 500
DAILY_REQUESTS = 10
VISIBILITIES = ("private", "friends")
REPORT_REASONS = ("spam", "quay_roi", "gia_mao", "khac")
NOT_FOUND = "Không tìm thấy người dùng"


class SocialError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _pair(a: int, b: int) -> tuple[int, int]:
    return (a, b) if a < b else (b, a)


# ---------- truy vấn cơ bản ----------
def are_friends(a: int, b: int) -> bool:
    with db.connect() as conn:
        return _friends(conn, a, b)


def _friends(conn: sqlite3.Connection, a: int, b: int) -> bool:
    x, y = _pair(a, b)
    return conn.execute("SELECT 1 FROM friendships WHERE user_a=? AND user_b=?", (x, y)).fetchone() is not None


def friend_ids(user_id: int) -> list[int]:
    with db.connect() as conn:
        return [r[0] for r in conn.execute(
            "SELECT user_b FROM friendships WHERE user_a=? UNION SELECT user_a FROM friendships WHERE user_b=?",
            (user_id, user_id))]


def is_blocked(a: int, b: int) -> bool:
    """a chặn b hoặc b chặn a."""
    with db.connect() as conn:
        return _blocked(conn, a, b)


def _blocked(conn: sqlite3.Connection, a: int, b: int) -> bool:
    return conn.execute("SELECT 1 FROM blocks WHERE (blocker=? AND blocked=?) OR (blocker=? AND blocked=?)",
                        (a, b, b, a)).fetchone() is not None


def _count_friends(conn: sqlite3.Connection, user_id: int) -> int:
    return conn.execute("SELECT COUNT(*) FROM friendships WHERE user_a=? OR user_b=?", (user_id, user_id)).fetchone()[0]


def _make_friends(conn: sqlite3.Connection, a: int, b: int) -> None:
    if _count_friends(conn, a) >= MAX_FRIENDS or _count_friends(conn, b) >= MAX_FRIENDS:
        raise SocialError(409, f"Mỗi người tối đa {MAX_FRIENDS} bạn.")
    x, y = _pair(a, b)
    conn.execute("INSERT OR IGNORE INTO friendships(user_a,user_b,created_at) VALUES(?,?,?)", (x, y, db.now()))
    conn.execute("DELETE FROM friend_requests WHERE (from_user=? AND to_user=?) OR (from_user=? AND to_user=?)",
                 (a, b, b, a))


def relation(viewer: int, other: int) -> str:
    if viewer == other:
        return "self"
    with db.connect() as conn:
        if _friends(conn, viewer, other):
            return "friends"
        if conn.execute("SELECT 1 FROM friend_requests WHERE from_user=? AND to_user=?", (viewer, other)).fetchone():
            return "request_sent"
        if conn.execute("SELECT 1 FROM friend_requests WHERE from_user=? AND to_user=?", (other, viewer)).fetchone():
            return "request_received"
    return "none"


# ---------- tìm người, lời mời ----------
def search(viewer: int, username: str) -> dict | None:
    """Tìm CHÍNH XÁC username (không dò theo tiền tố, để không bị quét danh sách người dùng)."""
    target = users.find_by_username(username)
    if not target or target.id == viewer or is_blocked(viewer, target.id):
        return None
    prof = users.public_profiles([target.id])[target.id]
    return {**prof, "relation": relation(viewer, target.id)}


def send_request(from_id: int, username: str) -> dict:
    target = users.find_by_username(username)
    if not target or is_blocked(from_id, target.id):
        raise SocialError(404, NOT_FOUND)
    if target.id == from_id:
        raise SocialError(400, "Bạn không thể kết bạn với chính mình.")
    rel = relation(from_id, target.id)
    if rel == "friends":
        raise SocialError(409, "Hai bạn đã là bạn bè.")
    if rel == "request_sent":
        return {"status": "request_sent", "user": users.public_profiles([target.id])[target.id]}
    if count_today(from_id, "friend_request_sent") >= DAILY_REQUESTS:
        raise SocialError(429, f"Bạn đã gửi {DAILY_REQUESTS} lời mời hôm nay, thử lại ngày mai.")
    prof = users.public_profiles([target.id])[target.id]
    with db._lock, db.connect() as conn:
        if rel == "request_received":  # hai bên cùng muốn kết bạn → thành bạn luôn
            _make_friends(conn, from_id, target.id)
            status = "friends"
        else:
            conn.execute("INSERT OR IGNORE INTO friend_requests(from_user,to_user,created_at) VALUES(?,?,?)",
                         (from_id, target.id, db.now()))
            status = "request_sent"
    log_event(from_id, "friend_request_sent", data={"to": target.id, "status": status})
    return {"status": status, "user": prof}


def list_requests(user_id: int) -> dict:
    with db.connect() as conn:
        inc = conn.execute("SELECT id, from_user AS other, created_at FROM friend_requests WHERE to_user=? "
                           "ORDER BY id DESC", (user_id,)).fetchall()
        out = conn.execute("SELECT id, to_user AS other, created_at FROM friend_requests WHERE from_user=? "
                           "ORDER BY id DESC", (user_id,)).fetchall()
    prof = users.public_profiles([r["other"] for r in (*inc, *out)])
    fmt = lambda rows: [{"id": r["id"], "user": prof[r["other"]], "created_at": r["created_at"]}  # noqa: E731
                        for r in rows if r["other"] in prof]
    return {"incoming": fmt(inc), "outgoing": fmt(out)}


def accept_request(user_id: int, request_id: int) -> dict:
    with db._lock, db.connect() as conn:
        r = conn.execute("SELECT from_user FROM friend_requests WHERE id=? AND to_user=?",
                         (request_id, user_id)).fetchone()
        if not r:
            raise SocialError(404, "Không tìm thấy lời mời")
        if _blocked(conn, user_id, r["from_user"]):
            conn.execute("DELETE FROM friend_requests WHERE id=?", (request_id,))
            raise SocialError(404, "Không tìm thấy lời mời")
        _make_friends(conn, user_id, r["from_user"])
    log_event(user_id, "friend_added", data={"friend": r["from_user"], "via": "request"})
    return users.public_profiles([r["from_user"]])[r["from_user"]]


def decline_request(user_id: int, request_id: int) -> None:
    with db._lock, db.connect() as conn:
        if not conn.execute("DELETE FROM friend_requests WHERE id=? AND to_user=?", (request_id, user_id)).rowcount:
            raise SocialError(404, "Không tìm thấy lời mời")


def cancel_request(user_id: int, request_id: int) -> None:
    with db._lock, db.connect() as conn:
        if not conn.execute("DELETE FROM friend_requests WHERE id=? AND from_user=?", (request_id, user_id)).rowcount:
            raise SocialError(404, "Không tìm thấy lời mời")


# ---------- danh sách bạn, huỷ kết bạn ----------
def list_friends(user_id: int) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT user_b AS other, created_at FROM friendships WHERE user_a=? "
            "UNION ALL SELECT user_a AS other, created_at FROM friendships WHERE user_b=?",
            (user_id, user_id)).fetchall()
    prof = users.public_profiles([r["other"] for r in rows])
    out = [{**prof[r["other"]], "since": r["created_at"]} for r in rows if r["other"] in prof]
    return sorted(out, key=lambda f: (f["display_name"] or f["username"]).lower())


def summary(user_id: int) -> dict:
    with db.connect() as conn:
        return {"friends": _count_friends(conn, user_id),
                "incoming": conn.execute("SELECT COUNT(*) FROM friend_requests WHERE to_user=?",
                                         (user_id,)).fetchone()[0]}


def remove_friend(user_id: int, other_id: int) -> None:
    x, y = _pair(user_id, other_id)
    with db._lock, db.connect() as conn:
        if not conn.execute("DELETE FROM friendships WHERE user_a=? AND user_b=?", (x, y)).rowcount:
            raise SocialError(404, "Hai bạn chưa là bạn bè")
    log_event(user_id, "friend_removed", data={"friend": other_id})


# ---------- link mời cá nhân ----------
def _new_code() -> str:
    return secrets.token_urlsafe(9)  # 12 ký tự


def get_invite(user_id: int) -> str:
    with db._lock, db.connect() as conn:
        r = conn.execute("SELECT code FROM invite_links WHERE user_id=?", (user_id,)).fetchone()
        if r:
            return r["code"]
        code = _new_code()
        conn.execute("INSERT INTO invite_links(user_id,code,created_at) VALUES(?,?,?)", (user_id, code, db.now()))
        return code


def regenerate_invite(user_id: int) -> str:
    code = _new_code()
    with db._lock, db.connect() as conn:
        conn.execute("INSERT INTO invite_links(user_id,code,created_at) VALUES(?,?,?) "
                     "ON CONFLICT(user_id) DO UPDATE SET code=excluded.code, created_at=excluded.created_at",
                     (user_id, code, db.now()))
    return code


def inviter_of(code: str) -> dict | None:
    """Người sở hữu mã mời (thông tin công khai tối thiểu), None nếu mã sai/đã đổi."""
    with db.connect() as conn:
        r = conn.execute("SELECT user_id FROM invite_links WHERE code=?", ((code or "").strip(),)).fetchone()
    if not r:
        return None
    user = users.get_user(r["user_id"])
    if not user or not users.find_by_username(user.username):  # tài khoản đã khoá thì mã mời vô hiệu
        return None
    return users.public_profiles([user.id])[user.id]


def accept_invite(user_id: int, code: str) -> dict:
    """Dùng mã mời: thành bạn ngay với người đã chia sẻ link."""
    inviter = inviter_of(code)
    if not inviter:
        raise SocialError(404, "Link mời không hợp lệ hoặc đã bị đổi.")
    if inviter["id"] == user_id:
        raise SocialError(400, "Đây là link mời của chính bạn.")
    with db._lock, db.connect() as conn:
        if _blocked(conn, user_id, inviter["id"]):
            raise SocialError(404, "Link mời không hợp lệ hoặc đã bị đổi.")
        if not _friends(conn, user_id, inviter["id"]):
            _make_friends(conn, user_id, inviter["id"])
    log_event(user_id, "friend_added", data={"friend": inviter["id"], "via": "invite"})
    return inviter


# ---------- chặn ----------
def block(user_id: int, target_id: int) -> None:
    if target_id == user_id:
        raise SocialError(400, "Bạn không thể chặn chính mình.")
    if target_id not in users.public_profiles([target_id]):
        raise SocialError(404, NOT_FOUND)
    x, y = _pair(user_id, target_id)
    with db._lock, db.connect() as conn:
        conn.execute("INSERT OR IGNORE INTO blocks(blocker,blocked,created_at) VALUES(?,?,?)",
                     (user_id, target_id, db.now()))
        conn.execute("DELETE FROM friendships WHERE user_a=? AND user_b=?", (x, y))
        conn.execute("DELETE FROM friend_requests WHERE (from_user=? AND to_user=?) OR (from_user=? AND to_user=?)",
                     (user_id, target_id, target_id, user_id))
    log_event(user_id, "user_blocked", data={"blocked": target_id})


def unblock(user_id: int, target_id: int) -> None:
    with db._lock, db.connect() as conn:
        conn.execute("DELETE FROM blocks WHERE blocker=? AND blocked=?", (user_id, target_id))


def blocked_ids(user_id: int) -> set[int]:
    """Những người user này đã chặn (tin của họ bị ẩn với user)."""
    with db.connect() as conn:
        return {r[0] for r in conn.execute("SELECT blocked FROM blocks WHERE blocker=?", (user_id,))}


def list_blocks(user_id: int) -> list[dict]:
    with db.connect() as conn:
        ids = [r[0] for r in conn.execute("SELECT blocked FROM blocks WHERE blocker=? ORDER BY created_at DESC",
                                          (user_id,))]
    prof = users.public_profiles(ids)
    return [prof[i] for i in ids if i in prof]


# ---------- báo cáo ----------
def report_user(reporter: int, target_id: int, reason: str, detail: str | None) -> int:
    if reason not in REPORT_REASONS:
        raise SocialError(400, f"reason phải thuộc {list(REPORT_REASONS)}")
    if target_id == reporter:
        raise SocialError(400, "Bạn không thể báo cáo chính mình.")
    if target_id not in users.public_profiles([target_id]):
        raise SocialError(404, NOT_FOUND)
    with db._lock, db.connect() as conn:
        rid = conn.execute("INSERT INTO user_reports(reporter_id,reported_id,reason,detail,created_at) "
                           "VALUES(?,?,?,?,?)",
                           (reporter, target_id, reason, (detail or "").strip()[:500] or None, db.now())).lastrowid
    log_event(reporter, "user_reported", data={"reported": target_id, "reason": reason})
    return rid


def list_reports(resolved: bool = False, limit: int = 100) -> list[dict]:
    cond = "resolved_at IS NOT NULL" if resolved else "resolved_at IS NULL"
    with db.connect() as conn:
        rows = [dict(r) for r in conn.execute(
            f"SELECT * FROM user_reports WHERE {cond} ORDER BY id DESC LIMIT ?", (limit,))]
        counts = {r[0]: r[1] for r in conn.execute(
            "SELECT reported_id, COUNT(*) FROM user_reports WHERE resolved_at IS NULL GROUP BY reported_id")}
    prof = users.public_profiles([x for r in rows for x in (r["reporter_id"], r["reported_id"])])
    return [{"id": r["id"], "reason": r["reason"], "detail": r["detail"], "created_at": r["created_at"],
             "resolved_at": r["resolved_at"], "reporter": prof.get(r["reporter_id"]),
             "reported": prof.get(r["reported_id"]), "open_reports_against": counts.get(r["reported_id"], 0)}
            for r in rows]


def resolve_report(report_id: int, admin_id: int) -> bool:
    with db._lock, db.connect() as conn:
        return bool(conn.execute("UPDATE user_reports SET resolved_at=?, resolved_by=? WHERE id=? AND resolved_at IS NULL",
                                 (db.now(), admin_id, report_id)).rowcount)


# ---------- quyền riêng tư ----------
def get_default_visibility(user_id: int) -> str:
    with db.connect() as conn:
        r = conn.execute("SELECT default_visibility FROM user_settings WHERE user_id=?", (user_id,)).fetchone()
    return r["default_visibility"] if r else "friends"


def set_default_visibility(user_id: int, visibility: str) -> None:
    if visibility not in VISIBILITIES:
        raise SocialError(400, f"visibility phải thuộc {list(VISIBILITIES)}")
    with db._lock, db.connect() as conn:
        conn.execute("INSERT INTO user_settings(user_id,default_visibility) VALUES(?,?) "
                     "ON CONFLICT(user_id) DO UPDATE SET default_visibility=excluded.default_visibility",
                     (user_id, visibility))


def private_by_default(user_ids: list[int]) -> set[int]:
    """Trong danh sách này, ai đặt mặc định là riêng tư."""
    ids = list(set(user_ids))
    if not ids:
        return set()
    with db.connect() as conn:
        return {r[0] for r in conn.execute(
            f"SELECT user_id FROM user_settings WHERE default_visibility='private' "
            f"AND user_id IN ({','.join('?' * len(ids))})", ids)}


# ---------- xoá tài khoản / xuất dữ liệu ----------
def delete_user_data(user_id: int) -> None:
    with db._lock, db.connect() as conn:
        conn.execute("DELETE FROM friendships WHERE user_a=? OR user_b=?", (user_id, user_id))
        conn.execute("DELETE FROM friend_requests WHERE from_user=? OR to_user=?", (user_id, user_id))
        conn.execute("DELETE FROM blocks WHERE blocker=? OR blocked=?", (user_id, user_id))
        conn.execute("DELETE FROM user_reports WHERE reporter_id=? OR reported_id=?", (user_id, user_id))
        conn.execute("DELETE FROM invite_links WHERE user_id=?", (user_id,))
        conn.execute("DELETE FROM user_settings WHERE user_id=?", (user_id,))


def export_data(user_id: int) -> dict:
    return {"friends": [{"username": f["username"], "since": f["since"]} for f in list_friends(user_id)],
            "blocked": [b["username"] for b in list_blocks(user_id)],
            "default_visibility": get_default_visibility(user_id)}
