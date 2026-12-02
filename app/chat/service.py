"""Chat 1-1 và nhóm: cuộc trò chuyện, thành viên, tin nhắn (chữ / thẻ quán / hệ thống), chặn và báo cáo tin nhắn.

Quy tắc:
- 1-1 là nhóm 2 người (cùng mô hình); chỉ giữa bạn bè và không bị chặn. Vào nhóm KHÔNG tự thành bạn và không mở thư viện.
- Thẻ quán là bản chụp lúc gửi (không phụ thuộc việc người gửi sau này bỏ lưu quán); chỉ gửi được quán đã có địa chỉ.
  Xoá tin thì thẻ biến khỏi nhóm. Ghi chú riêng không bao giờ kèm; sao/nhận xét chỉ khi người gửi chọn.
- Người bị bạn chặn: tin của họ trong nhóm chung bị ẩn với bạn (không hiện, không đếm chưa đọc, không phát realtime).
- Tin nhắn lưu đến khi nhóm bị xoá. Xoá tài khoản: tin của người đó thành "Người dùng đã xoá tài khoản".
"""
import json
import secrets
import sqlite3

from ..accounts import users
from ..core import db
from ..core.events import log_event
from ..places import shared
from ..social import service as social
from . import realtime

MAX_MEMBERS = 30
MAX_GROUPS = 20
MAX_TEXT = 2000
MAX_NAME = 60
DELETED_USER = 0  # sender_id của tin do người dùng đã xoá tài khoản gửi
DELETED_USER_NAME = "Người dùng đã xoá tài khoản"
NOT_FOUND = "Không tìm thấy cuộc trò chuyện"


class ChatError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _token() -> str:
    return secrets.token_urlsafe(16)


# ---------- truy vấn cơ bản ----------
def _conv(conn: sqlite3.Connection, conv_id: int) -> sqlite3.Row:
    r = conn.execute("SELECT * FROM conversations WHERE id=? AND deleted_at IS NULL", (conv_id,)).fetchone()
    if not r:
        raise ChatError(404, NOT_FOUND)
    return r


def _require_member(conn: sqlite3.Connection, conv_id: int, user_id: int) -> tuple[sqlite3.Row, sqlite3.Row]:
    conv = _conv(conn, conv_id)
    m = conn.execute("SELECT * FROM conversation_members WHERE conversation_id=? AND user_id=?",
                     (conv_id, user_id)).fetchone()
    if not m:
        raise ChatError(404, NOT_FOUND)  # không phải thành viên thì như không tồn tại
    return conv, m


def _member_rows(conn: sqlite3.Connection, conv_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM conversation_members WHERE conversation_id=? ORDER BY joined_at, user_id",
                        (conv_id,)).fetchall()


def _member_ids(conv_id: int) -> list[int]:
    with db.connect() as conn:
        return [r["user_id"] for r in _member_rows(conn, conv_id)]


def _profile(uid: int | None, profiles: dict[int, dict]) -> dict | None:
    if uid is None:
        return None
    if uid == DELETED_USER:
        return {"id": DELETED_USER, "username": None, "display_name": DELETED_USER_NAME}
    return profiles.get(uid)


def _message(row: sqlite3.Row, profiles: dict[int, dict]) -> dict:
    deleted = bool(row["deleted_at"])
    payload = json.loads(row["payload"]) if row["payload"] and not deleted else None
    return {"id": row["id"], "conversation_id": row["conversation_id"], "kind": row["kind"],
            "sender": _profile(row["sender_id"], profiles), "text": None if deleted else row["body"],
            "card": payload["card"] if payload else None, "created_at": row["created_at"], "deleted": deleted}


def _messages(rows: list[sqlite3.Row]) -> list[dict]:
    profiles = users.public_profiles([r["sender_id"] for r in rows if r["sender_id"]])
    return [_message(r, profiles) for r in rows]


def _insert(conn: sqlite3.Connection, conv_id: int, sender_id: int | None, kind: str, body: str | None,
            payload: dict | None = None) -> int:
    return conn.execute(
        "INSERT INTO messages(conversation_id,sender_id,kind,body,payload,created_at) VALUES(?,?,?,?,?,?)",
        (conv_id, sender_id, kind, body, json.dumps(payload, ensure_ascii=False) if payload else None, db.now())).lastrowid


def _load(msg_id: int) -> dict:
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM messages WHERE id=?", (msg_id,)).fetchone()
    return _messages([row])[0]


def _publish_message(msg_id: int) -> dict:
    """Phát tin mới tới các thành viên (trừ người đã chặn người gửi)."""
    msg = _load(msg_id)
    sender = (msg["sender"] or {}).get("id")
    targets = [uid for uid in _member_ids(msg["conversation_id"])
               if not sender or sender not in social.blocked_ids(uid)]
    realtime.broker.publish(targets, {"type": "message", "id": msg_id, "conversation_id": msg["conversation_id"],
                                      "message": msg})
    return msg


def _notify(conv_id: int, extra_users: list[int] | None = None, kind: str = "conversation_updated") -> None:
    realtime.broker.publish([*_member_ids(conv_id), *(extra_users or [])], {"type": kind, "conversation_id": conv_id})


def _system(conn: sqlite3.Connection, conv_id: int, text: str) -> int:
    return _insert(conn, conv_id, None, "system", text)


def _name_of(uid: int) -> str:
    p = users.public_profiles([uid]).get(uid)
    return (p["display_name"] or p["username"]) if p else "Ai đó"


# ---------- tạo cuộc trò chuyện ----------
def _check_friend(user_id: int, other: int) -> None:
    if other == user_id:
        raise ChatError(400, "Không thể tự nhắn cho chính mình.")
    if other not in users.public_profiles([other]) or social.is_blocked(user_id, other):
        raise ChatError(404, "Không tìm thấy người dùng")
    if not social.are_friends(user_id, other):
        raise ChatError(403, "Chỉ nhắn tin và thêm vào nhóm được với bạn bè.")


def open_direct(user_id: int, friend_id: int) -> dict:
    _check_friend(user_id, friend_id)
    key = f"{min(user_id, friend_id)}:{max(user_id, friend_id)}"
    now = db.now()
    with db._lock, db.connect() as conn:
        row = conn.execute("SELECT id FROM conversations WHERE direct_key=? AND deleted_at IS NULL", (key,)).fetchone()
        if row:
            conv_id = row["id"]
        else:
            conv_id = conn.execute("INSERT INTO conversations(kind,created_by,direct_key,created_at) VALUES('direct',?,?,?)",
                                   (user_id, key, now)).lastrowid
            for uid in (user_id, friend_id):
                conn.execute("INSERT INTO conversation_members(conversation_id,user_id,role,joined_at) VALUES(?,?,?,?)",
                             (conv_id, uid, "member", now))
    _notify(conv_id)
    return get_conversation(user_id, conv_id)


def _group_count(conn: sqlite3.Connection, user_id: int) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM conversation_members m JOIN conversations c ON c.id=m.conversation_id "
        "WHERE m.user_id=? AND c.kind='group' AND c.deleted_at IS NULL", (user_id,)).fetchone()[0]


def create_group(user_id: int, name: str, member_ids: list[int]) -> dict:
    name = (name or "").strip()
    if not 1 <= len(name) <= MAX_NAME:
        raise ChatError(400, f"Tên nhóm 1–{MAX_NAME} ký tự.")
    others = list(dict.fromkeys(i for i in member_ids if i != user_id))
    if len(others) + 1 > MAX_MEMBERS:
        raise ChatError(409, f"Mỗi nhóm tối đa {MAX_MEMBERS} thành viên.")
    for uid in others:
        _check_friend(user_id, uid)
    now = db.now()
    with db._lock, db.connect() as conn:
        if _group_count(conn, user_id) >= MAX_GROUPS:
            raise ChatError(409, f"Bạn chỉ tham gia tối đa {MAX_GROUPS} nhóm.")
        conv_id = conn.execute("INSERT INTO conversations(kind,name,created_by,created_at) VALUES('group',?,?,?)",
                               (name, user_id, now)).lastrowid
        conn.execute("INSERT INTO conversation_members(conversation_id,user_id,role,joined_at) VALUES(?,?,?,?)",
                     (conv_id, user_id, "owner", now))
        for uid in others:
            conn.execute("INSERT INTO conversation_members(conversation_id,user_id,role,joined_at) VALUES(?,?,?,?)",
                         (conv_id, uid, "member", now))
        mid = _system(conn, conv_id, f"{_name_of(user_id)} đã tạo nhóm “{name}”")
    _publish_message(mid)
    log_event(user_id, "chat_group_created", data={"conversation_id": conv_id, "members": len(others) + 1})
    return get_conversation(user_id, conv_id)


# ---------- đọc ----------
def _unread(conn: sqlite3.Connection, user_id: int, conv_id: int, last_read: int, hidden: set[int]) -> int:
    marks = ",".join("?" * len(hidden))
    extra = f" AND COALESCE(sender_id,-1) NOT IN ({marks})" if hidden else ""
    return conn.execute(
        "SELECT COUNT(*) FROM messages WHERE conversation_id=? AND id>? AND deleted_at IS NULL AND kind<>'system' "
        f"AND COALESCE(sender_id,-1)<>?{extra}", [conv_id, last_read, user_id, *hidden]).fetchone()[0]


def _last_visible(conn: sqlite3.Connection, conv_id: int, hidden: set[int]) -> sqlite3.Row | None:
    marks = ",".join("?" * len(hidden))
    extra = f" AND COALESCE(sender_id,-1) NOT IN ({marks})" if hidden else ""
    return conn.execute(f"SELECT * FROM messages WHERE conversation_id=? AND deleted_at IS NULL{extra} "
                        "ORDER BY id DESC LIMIT 1", [conv_id, *hidden]).fetchone()


def _summary(conn: sqlite3.Connection, conv: sqlite3.Row, me: sqlite3.Row, hidden: set[int]) -> dict:
    members = _member_rows(conn, conv["id"])
    profiles = users.public_profiles([m["user_id"] for m in members])
    people = [{**profiles[m["user_id"]], "role": m["role"]} for m in members if m["user_id"] in profiles]
    if conv["kind"] == "direct":
        other = next((p for p in people if p["id"] != me["user_id"]), None)
        name = (other["display_name"] or other["username"]) if other else "Cuộc trò chuyện"
    else:
        name = conv["name"]
    last = _last_visible(conn, conv["id"], hidden)
    return {"id": conv["id"], "kind": conv["kind"], "name": name, "role": me["role"], "members": people,
            "unread": _unread(conn, me["user_id"], conv["id"], me["last_read_message_id"], hidden),
            "last_message": _messages([last])[0] if last else None, "created_at": conv["created_at"],
            "join_token": conv["join_token"] if me["role"] == "owner" else None}


def get_conversation(user_id: int, conv_id: int) -> dict:
    with db.connect() as conn:
        conv, me = _require_member(conn, conv_id, user_id)
        return _summary(conn, conv, me, social.blocked_ids(user_id))


def list_conversations(user_id: int) -> list[dict]:
    hidden = social.blocked_ids(user_id)
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT c.*, m.role AS m_role, m.last_read_message_id AS m_read, m.user_id AS m_user, m.joined_at AS m_joined, "
            "m.conversation_id AS m_conv FROM conversations c JOIN conversation_members m ON m.conversation_id=c.id "
            "WHERE m.user_id=? AND c.deleted_at IS NULL", (user_id,)).fetchall()
        out = []
        for r in rows:
            me = {"user_id": user_id, "role": r["m_role"], "last_read_message_id": r["m_read"]}
            out.append(_summary(conn, r, me, hidden))
    out.sort(key=lambda c: (c["last_message"]["id"] if c["last_message"] else 0, c["id"]), reverse=True)
    return out


def unread_total(user_id: int) -> int:
    return sum(c["unread"] for c in list_conversations(user_id))


def get_messages(user_id: int, conv_id: int, before: int | None = None, after: int | None = None,
                 limit: int = 50) -> dict:
    """Tin nhắn của một cuộc trò chuyện, tăng dần theo id. `before` = trang cũ hơn, `after` = bù tin mới."""
    limit = min(max(limit, 1), 200)
    hidden = social.blocked_ids(user_id)
    marks = ",".join("?" * len(hidden))
    extra = f" AND COALESCE(sender_id,-1) NOT IN ({marks})" if hidden else ""
    with db.connect() as conn:
        _require_member(conn, conv_id, user_id)
        if after is not None:
            rows = conn.execute(f"SELECT * FROM messages WHERE conversation_id=? AND id>?{extra} ORDER BY id LIMIT ?",
                                [conv_id, after, *hidden, limit]).fetchall()
            has_more = len(rows) == limit
        else:
            cond, args = ("AND id<?", [before]) if before is not None else ("", [])
            rows = conn.execute(f"SELECT * FROM messages WHERE conversation_id=? {cond}{extra} ORDER BY id DESC LIMIT ?",
                                [conv_id, *args, *hidden, limit + 1]).fetchall()
            has_more = len(rows) > limit
            rows = list(reversed(rows[:limit]))
    return {"messages": _messages(rows), "has_more": has_more}


def messages_after(user_id: int, after_id: int, limit: int = 200) -> list[dict]:
    """Bù tin đã lỡ khi SSE kết nối lại: mọi tin có id > after_id trong các cuộc trò chuyện của user."""
    hidden = social.blocked_ids(user_id)
    marks = ",".join("?" * len(hidden))
    extra = f" AND COALESCE(m.sender_id,-1) NOT IN ({marks})" if hidden else ""
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT m.* FROM messages m JOIN conversation_members cm ON cm.conversation_id=m.conversation_id "
            f"JOIN conversations c ON c.id=m.conversation_id WHERE cm.user_id=? AND c.deleted_at IS NULL AND m.id>? "
            f"AND m.deleted_at IS NULL{extra} ORDER BY m.id LIMIT ?", [user_id, after_id, *hidden, limit]).fetchall()
    return [{"type": "message", "id": m["id"], "conversation_id": m["conversation_id"], "message": m}
            for m in _messages(rows)]


def mark_read(user_id: int, conv_id: int, upto: int) -> None:
    with db._lock, db.connect() as conn:
        _require_member(conn, conv_id, user_id)
        top = conn.execute("SELECT COALESCE(MAX(id),0) FROM messages WHERE conversation_id=?", (conv_id,)).fetchone()[0]
        conn.execute("UPDATE conversation_members SET last_read_message_id=MAX(last_read_message_id, ?) "
                     "WHERE conversation_id=? AND user_id=?", (min(upto, top), conv_id, user_id))


# ---------- gửi / xoá tin ----------
def _check_can_send(conn: sqlite3.Connection, conv: sqlite3.Row, user_id: int) -> None:
    if conv["kind"] == "direct":
        others = [m["user_id"] for m in _member_rows(conn, conv["id"]) if m["user_id"] != user_id]
        if not others or social.is_blocked(user_id, others[0]):
            raise ChatError(403, "Bạn không thể nhắn tin cho người này.")
        if not social.are_friends(user_id, others[0]):
            raise ChatError(403, "Hai bạn không còn là bạn bè nên không nhắn tin được nữa.")


def send_text(user_id: int, conv_id: int, text: str) -> dict:
    text = (text or "").strip()
    if not text:
        raise ChatError(400, "Tin nhắn trống.")
    if len(text) > MAX_TEXT:
        raise ChatError(400, f"Tin nhắn tối đa {MAX_TEXT} ký tự.")
    with db._lock, db.connect() as conn:
        conv, _ = _require_member(conn, conv_id, user_id)
        _check_can_send(conn, conv, user_id)
        mid = _insert(conn, conv_id, user_id, "text", text)
    return _publish_message(mid)


def send_assistant_reply(user_id: int, conv_id: int, text: str) -> dict:
    """Persist a MealMeal reply as a public bot message after the caller has authorized the request."""
    with db._lock, db.connect() as conn:
        _require_member(conn, conv_id, user_id)
        mid = _insert(conn, conv_id, None, "system", text[:MAX_TEXT])
    return _publish_message(mid)


def create_poll(user_id: int, conv_id: int, question: str, options: list[int]) -> dict:
    question = (question or "").strip()[:160]
    ids = list(dict.fromkeys(options))
    if not question or not 2 <= len(ids) <= 10:
        raise ChatError(400, "Bình chọn cần câu hỏi và từ 2 đến 10 quán.")
    with db._lock, db.connect() as conn:
        conv, _ = _require_member(conn, conv_id, user_id)
        if conv["kind"] != "group":
            raise ChatError(400, "Bình chọn chỉ dùng trong nhóm.")
        rows = conn.execute(
            "SELECT m.id,m.payload FROM messages m WHERE m.conversation_id=? AND m.kind='place' AND m.deleted_at IS NULL",
            (conv_id,)).fetchall()
        by_ref = {}
        for row in rows:
            payload = json.loads(row["payload"] or "{}")
            by_ref[payload.get("card", {}).get("ref")] = payload.get("card")
        cards = [by_ref.get(i) for i in ids]
        if any(not c for c in cards):
            raise ChatError(400, "Chỉ chọn quán đã gửi vào nhóm.")
        pid = conn.execute("INSERT INTO polls(conversation_id,created_by,question,options,created_at) VALUES(?,?,?,?,?)",
                           (conv_id, user_id, question, json.dumps(cards, ensure_ascii=False), db.now())).lastrowid
        mid = _system(conn, conv_id, f"{_name_of(user_id)} đã tạo bình chọn: {question}")
    _publish_message(mid)
    _notify(conv_id)
    return get_poll(user_id, conv_id, pid)


def _poll_dict(conn: sqlite3.Connection, poll: sqlite3.Row, user_id: int) -> dict:
    votes = conn.execute("SELECT v.option_index,v.user_id,u.username,u.display_name FROM poll_votes v JOIN users u ON u.id=v.user_id WHERE v.poll_id=? ORDER BY v.created_at",
                         (poll["id"],)).fetchall()
    return {"id": poll["id"], "conversation_id": poll["conversation_id"], "created_by": poll["created_by"],
            "question": poll["question"], "options": json.loads(poll["options"]), "status": poll["status"],
            "created_at": poll["created_at"], "closed_at": poll["closed_at"],
            "votes": [{"option_index": v["option_index"], "user": {"id": v["user_id"], "username": v["username"], "display_name": v["display_name"]}} for v in votes],
            "my_vote": next((v["option_index"] for v in votes if v["user_id"] == user_id), None)}


def list_polls(user_id: int, conv_id: int) -> list[dict]:
    with db.connect() as conn:
        _require_member(conn, conv_id, user_id)
        rows = conn.execute("SELECT * FROM polls WHERE conversation_id=? ORDER BY id DESC", (conv_id,)).fetchall()
        return [_poll_dict(conn, r, user_id) for r in rows]


def get_poll(user_id: int, conv_id: int, poll_id: int) -> dict:
    with db.connect() as conn:
        _require_member(conn, conv_id, user_id)
        row = conn.execute("SELECT * FROM polls WHERE id=? AND conversation_id=?", (poll_id, conv_id)).fetchone()
        if not row:
            raise ChatError(404, "Không tìm thấy bình chọn")
        return _poll_dict(conn, row, user_id)


def vote_poll(user_id: int, conv_id: int, poll_id: int, option_index: int) -> dict:
    with db._lock, db.connect() as conn:
        _require_member(conn, conv_id, user_id)
        poll = conn.execute("SELECT * FROM polls WHERE id=? AND conversation_id=?", (poll_id, conv_id)).fetchone()
        if not poll:
            raise ChatError(404, "Không tìm thấy bình chọn")
        if poll["status"] != "open":
            raise ChatError(409, "Bình chọn đã đóng.")
        if not 0 <= option_index < len(json.loads(poll["options"])):
            raise ChatError(400, "Lựa chọn không hợp lệ.")
        conn.execute("INSERT INTO poll_votes(poll_id,user_id,option_index,created_at) VALUES(?,?,?,?) ON CONFLICT(poll_id,user_id) DO UPDATE SET option_index=excluded.option_index,created_at=excluded.created_at",
                     (poll_id, user_id, option_index, db.now()))
    _notify(conv_id)
    return get_poll(user_id, conv_id, poll_id)


def close_poll(user_id: int, conv_id: int, poll_id: int) -> dict:
    with db._lock, db.connect() as conn:
        _, me = _require_member(conn, conv_id, user_id)
        poll = conn.execute("SELECT * FROM polls WHERE id=? AND conversation_id=?", (poll_id, conv_id)).fetchone()
        if not poll:
            raise ChatError(404, "Không tìm thấy bình chọn")
        if poll["created_by"] != user_id and me["role"] != "owner":
            raise ChatError(403, "Chỉ người tạo hoặc chủ nhóm được đóng bình chọn.")
        if poll["status"] == "open":
            conn.execute("UPDATE polls SET status='closed',closed_at=? WHERE id=?", (db.now(), poll_id))
            totals = conn.execute("SELECT option_index,COUNT(*) n FROM poll_votes WHERE poll_id=? GROUP BY option_index", (poll_id,)).fetchall()
            options = json.loads(poll["options"])
            counts = {r["option_index"]: r["n"] for r in totals}
            max_votes = max(counts.values(), default=0)
            leaders = [o.get("place", {}).get("name", "Quán") for i, o in enumerate(options) if counts.get(i, 0) == max_votes and max_votes]
            result = ("Chưa có phiếu." if not max_votes else
                      (f"Hoà giữa {' và '.join(leaders)} ({max_votes} phiếu). Nhóm cùng quyết nhé." if len(leaders) > 1 else
                       f"{leaders[0]} được chọn nhiều nhất ({max_votes} phiếu)."))
            breakdown = " · ".join(f"{o.get('place', {}).get('name', 'Quán')}: {counts.get(i, 0)}" for i, o in enumerate(options))
            mid = _system(conn, conv_id, f"Bình chọn đã đóng. {result} {breakdown}")
        else:
            mid = None
    if mid: _publish_message(mid)
    return get_poll(user_id, conv_id, poll_id)


def send_place(user_id: int, conv_id: int, user_place_id: int, with_rating: bool = False) -> dict:
    snap = shared.chat_snapshot(user_id, user_place_id, with_rating)
    if not snap:
        raise ChatError(409, "Quán này chưa có địa chỉ hoặc không còn trong thư viện của bạn nên chưa gửi được.")
    with db._lock, db.connect() as conn:
        conv, _ = _require_member(conn, conv_id, user_id)
        _check_can_send(conn, conv, user_id)
        mid = _insert(conn, conv_id, user_id, "place", None, snap)
    log_event(user_id, "chat_place_sent", data={"conversation_id": conv_id})
    return _publish_message(mid)


def delete_message(user_id: int, conv_id: int, msg_id: int) -> None:
    """Xoá tin của mình; chủ nhóm xoá được tin của bất kỳ ai trong nhóm. Thẻ quán/nội dung chữ bị xoá hẳn."""
    with db._lock, db.connect() as conn:
        conv, me = _require_member(conn, conv_id, user_id)
        row = conn.execute("SELECT * FROM messages WHERE id=? AND conversation_id=? AND deleted_at IS NULL "
                           "AND kind<>'system'", (msg_id, conv_id)).fetchone()
        if not row:
            raise ChatError(404, "Không tìm thấy tin nhắn")
        if row["sender_id"] != user_id and not (conv["kind"] == "group" and me["role"] == "owner"):
            raise ChatError(403, "Bạn chỉ xoá được tin của chính mình.")
        conn.execute("UPDATE messages SET body=NULL, payload=NULL, deleted_at=? WHERE id=?", (db.now(), msg_id))
    realtime.broker.publish(_member_ids(conv_id), {"type": "message_deleted", "conversation_id": conv_id,
                                                   "message_id": msg_id})


def save_card(user_id: int, conv_id: int, msg_id: int) -> str:
    """Lưu quán trong thẻ chat về thư viện của mình. Trả 'saved' | 'already'."""
    with db.connect() as conn:
        _require_member(conn, conv_id, user_id)
        row = conn.execute("SELECT * FROM messages WHERE id=? AND conversation_id=? AND kind='place' "
                           "AND deleted_at IS NULL", (msg_id, conv_id)).fetchone()
    if not row:
        raise ChatError(404, "Không tìm thấy thẻ quán")
    outcome = shared.save_from_snapshot(user_id, json.loads(row["payload"]),
                                        row["sender_id"] if row["sender_id"] else None)
    if not outcome:
        raise ChatError(409, "Không lưu được quán này.")
    log_event(user_id, "chat_place_saved", data={"conversation_id": conv_id, "outcome": outcome})
    return outcome


# ---------- quản lý nhóm ----------
def _group_owner(conn: sqlite3.Connection, conv_id: int, user_id: int) -> sqlite3.Row:
    conv, me = _require_member(conn, conv_id, user_id)
    if conv["kind"] != "group":
        raise ChatError(400, "Chỉ áp dụng cho nhóm.")
    if me["role"] != "owner":
        raise ChatError(403, "Chỉ chủ nhóm làm được việc này.")
    return conv


def add_members(user_id: int, conv_id: int, member_ids: list[int]) -> dict:
    """Thành viên nào cũng thêm được bạn bè CỦA MÌNH vào nhóm."""
    ids = list(dict.fromkeys(i for i in member_ids if i != user_id))
    with db.connect() as conn:
        conv, _ = _require_member(conn, conv_id, user_id)
        if conv["kind"] != "group":
            raise ChatError(400, "Chỉ thêm thành viên vào nhóm.")
        have = {m["user_id"] for m in _member_rows(conn, conv_id)}
    new = [i for i in ids if i not in have]
    for uid in new:
        _check_friend(user_id, uid)
    if len(have) + len(new) > MAX_MEMBERS:
        raise ChatError(409, f"Mỗi nhóm tối đa {MAX_MEMBERS} thành viên.")
    now = db.now()
    mids = []
    with db._lock, db.connect() as conn:
        for uid in new:
            if _group_count(conn, uid) >= MAX_GROUPS:
                continue  # người này đã đủ số nhóm tối đa: bỏ qua, không làm hỏng cả lượt thêm
            conn.execute("INSERT OR IGNORE INTO conversation_members(conversation_id,user_id,role,joined_at) "
                         "VALUES(?,?,'member',?)", (conv_id, uid, now))
            mids.append(_system(conn, conv_id, f"{_name_of(user_id)} đã thêm {_name_of(uid)} vào nhóm"))
    for mid in mids:
        _publish_message(mid)
    _notify(conv_id)
    return get_conversation(user_id, conv_id)


def _drop_member(conn: sqlite3.Connection, conv_id: int, target_id: int) -> None:
    conn.execute("DELETE FROM conversation_members WHERE conversation_id=? AND user_id=?", (conv_id, target_id))


def _after_departure(conn: sqlite3.Connection, conv: sqlite3.Row, departed_owner: bool) -> None:
    """Nhóm không còn ai thì đóng; chủ nhóm đi thì người vào sớm nhất lên làm chủ."""
    rest = _member_rows(conn, conv["id"])
    if not rest:
        conn.execute("UPDATE conversations SET deleted_at=?, join_token=NULL WHERE id=?", (db.now(), conv["id"]))
    elif departed_owner:
        conn.execute("UPDATE conversation_members SET role='owner' WHERE conversation_id=? AND user_id=?",
                     (conv["id"], rest[0]["user_id"]))


def leave(user_id: int, conv_id: int) -> None:
    with db._lock, db.connect() as conn:
        conv, me = _require_member(conn, conv_id, user_id)
        if conv["kind"] != "group":
            raise ChatError(400, "Cuộc trò chuyện 1-1 không rời được.")
        _drop_member(conn, conv_id, user_id)
        mid = _system(conn, conv_id, f"{_name_of(user_id)} đã rời nhóm")
        _after_departure(conn, conv, me["role"] == "owner")
    _publish_message(mid)
    _notify(conv_id, [user_id])


def remove_member(user_id: int, conv_id: int, target_id: int) -> None:
    with db._lock, db.connect() as conn:
        conv = _group_owner(conn, conv_id, user_id)
        if target_id == user_id:
            raise ChatError(400, "Muốn rời nhóm hãy dùng nút Rời nhóm.")
        if not conn.execute("SELECT 1 FROM conversation_members WHERE conversation_id=? AND user_id=?",
                            (conv_id, target_id)).fetchone():
            raise ChatError(404, "Người này không ở trong nhóm.")
        _drop_member(conn, conv_id, target_id)
        mid = _system(conn, conv_id, f"{_name_of(target_id)} đã bị mời ra khỏi nhóm")
    _publish_message(mid)
    _notify(conv_id, [target_id])


def rename(user_id: int, conv_id: int, name: str) -> dict:
    name = (name or "").strip()
    if not 1 <= len(name) <= MAX_NAME:
        raise ChatError(400, f"Tên nhóm 1–{MAX_NAME} ký tự.")
    with db._lock, db.connect() as conn:
        _group_owner(conn, conv_id, user_id)
        conn.execute("UPDATE conversations SET name=? WHERE id=?", (name, conv_id))
        mid = _system(conn, conv_id, f"{_name_of(user_id)} đã đổi tên nhóm thành “{name}”")
    _publish_message(mid)
    _notify(conv_id)
    return get_conversation(user_id, conv_id)


def set_join_link(user_id: int, conv_id: int, enabled: bool | None = None, regenerate: bool = False) -> str | None:
    """Bật/tắt/đổi link mời vào nhóm. Trả token hiện tại (None = đang tắt)."""
    with db._lock, db.connect() as conn:
        conv = _group_owner(conn, conv_id, user_id)
        token = conv["join_token"]
        if enabled is False:
            token = None
        elif enabled or regenerate or token:
            token = _token() if (regenerate or not token) else token
        conn.execute("UPDATE conversations SET join_token=? WHERE id=?", (token, conv_id))
    return token


def group_by_token(token: str) -> dict | None:
    """Thông tin công khai tối thiểu của nhóm qua link mời (để người chưa đăng nhập thấy mình được mời vào đâu)."""
    if not token:
        return None
    with db.connect() as conn:
        conv = conn.execute("SELECT * FROM conversations WHERE join_token=? AND kind='group' AND deleted_at IS NULL",
                            (token,)).fetchone()
        if not conv:
            return None
        n = conn.execute("SELECT COUNT(*) FROM conversation_members WHERE conversation_id=?", (conv["id"],)).fetchone()[0]
    return {"name": conv["name"], "members": n, "full": n >= MAX_MEMBERS}


def join_by_token(user_id: int, token: str) -> dict:
    now = db.now()
    mid = None
    with db._lock, db.connect() as conn:
        conv = conn.execute("SELECT * FROM conversations WHERE join_token=? AND kind='group' AND deleted_at IS NULL",
                            (token or "",)).fetchone()
        if not conv:
            raise ChatError(404, "Link mời không hợp lệ hoặc đã bị tắt.")
        if not conn.execute("SELECT 1 FROM conversation_members WHERE conversation_id=? AND user_id=?",
                            (conv["id"], user_id)).fetchone():
            if len(_member_rows(conn, conv["id"])) >= MAX_MEMBERS:
                raise ChatError(409, "Nhóm đã đủ thành viên.")
            if _group_count(conn, user_id) >= MAX_GROUPS:
                raise ChatError(409, f"Bạn chỉ tham gia tối đa {MAX_GROUPS} nhóm.")
            conn.execute("INSERT INTO conversation_members(conversation_id,user_id,role,joined_at) VALUES(?,?,'member',?)",
                         (conv["id"], user_id, now))
            mid = _system(conn, conv["id"], f"{_name_of(user_id)} đã tham gia nhóm qua link mời")
    if mid:
        _publish_message(mid)
        _notify(conv["id"])
        log_event(user_id, "chat_group_joined", data={"conversation_id": conv["id"]})
    return get_conversation(user_id, conv["id"])


# ---------- báo cáo tin nhắn ----------
def report_message(reporter: int, conv_id: int, msg_id: int, reason: str, detail: str | None) -> int:
    if reason not in social.REPORT_REASONS:
        raise ChatError(400, f"reason phải thuộc {list(social.REPORT_REASONS)}")
    with db._lock, db.connect() as conn:
        _require_member(conn, conv_id, reporter)
        row = conn.execute("SELECT * FROM messages WHERE id=? AND conversation_id=? AND kind<>'system' "
                           "AND deleted_at IS NULL", (msg_id, conv_id)).fetchone()
        if not row:
            raise ChatError(404, "Không tìm thấy tin nhắn")
        if row["sender_id"] == reporter:
            raise ChatError(400, "Bạn không thể báo cáo tin của chính mình.")
        before = conn.execute("SELECT * FROM messages WHERE conversation_id=? AND id<=? AND deleted_at IS NULL "
                              "ORDER BY id DESC LIMIT 6", (conv_id, msg_id)).fetchall()
        ctx = [{"id": m["id"], "sender": (m["sender_id"] or None), "kind": m["kind"], "text": m["body"],
                "card": (json.loads(m["payload"])["card"]["place"]["name"] if m["payload"] else None),
                "created_at": m["created_at"]} for m in reversed(before)]
        rid = conn.execute(
            "INSERT INTO message_reports(reporter_id,conversation_id,message_id,reported_id,reason,detail,context,created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (reporter, conv_id, msg_id, row["sender_id"], reason, (detail or "").strip()[:500] or None,
             json.dumps(ctx, ensure_ascii=False), db.now())).lastrowid
    log_event(reporter, "message_reported", data={"conversation_id": conv_id, "message_id": msg_id, "reason": reason})
    return rid


def _report_view(r: sqlite3.Row, profiles: dict[int, dict], names: dict[int, str]) -> dict:
    ctx = json.loads(r["context"]) if r["context"] else []
    for c in ctx:
        c["sender"] = profiles.get(c["sender"], {}).get("username") if c["sender"] else None
    return {"id": r["id"], "conversation_id": r["conversation_id"], "conversation": names.get(r["conversation_id"]),
            "message_id": r["message_id"], "reason": r["reason"], "detail": r["detail"], "context": ctx,
            "created_at": r["created_at"], "resolved_at": r["resolved_at"],
            "reporter": profiles.get(r["reporter_id"]), "reported": _profile(r["reported_id"], profiles)}


def _reports(where: str, args: list, limit: int = 100) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute(f"SELECT * FROM message_reports WHERE {where} ORDER BY id DESC LIMIT ?",
                            [*args, limit]).fetchall()
        names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM conversations")}
    ids = [x for r in rows for x in (r["reporter_id"], r["reported_id"]) if x]
    ids += [c["sender"] for r in rows for c in (json.loads(r["context"]) if r["context"] else []) if c["sender"]]
    profiles = users.public_profiles(ids)
    return [_report_view(r, profiles, names) for r in rows]


def list_message_reports(resolved: bool = False, limit: int = 100) -> list[dict]:
    """Cho admin hệ thống."""
    return _reports("resolved_at IS NOT NULL" if resolved else "resolved_at IS NULL", [], limit)


def resolve_message_report(report_id: int, admin_id: int) -> bool:
    with db._lock, db.connect() as conn:
        return bool(conn.execute("UPDATE message_reports SET resolved_at=?, resolved_by=? WHERE id=? "
                                 "AND resolved_at IS NULL", (db.now(), admin_id, report_id)).rowcount)


def owner_reports(user_id: int, conv_id: int) -> list[dict]:
    """Chủ nhóm xem các báo cáo chưa xử lý về tin trong nhóm của mình."""
    with db.connect() as conn:
        _group_owner(conn, conv_id, user_id)
    return _reports("conversation_id=? AND resolved_at IS NULL", [conv_id])


def resolve_owner_report(user_id: int, conv_id: int, report_id: int) -> bool:
    with db._lock, db.connect() as conn:
        _group_owner(conn, conv_id, user_id)
        return bool(conn.execute("UPDATE message_reports SET resolved_at=?, resolved_by=? WHERE id=? "
                                 "AND conversation_id=? AND resolved_at IS NULL",
                                 (db.now(), user_id, report_id, conv_id)).rowcount)


# ---------- xoá tài khoản / xuất dữ liệu ----------
def delete_user_data(user_id: int, delete_messages: bool = False) -> None:
    """Rời mọi nhóm (chủ nhóm chuyển cho người vào sớm nhất, nhóm trống thì đóng); tin của user thành
    'Người dùng đã xoá tài khoản'; nếu delete_messages thì nội dung chữ/thẻ quán cũng bị xoá."""
    with db._lock, db.connect() as conn:
        mine = conn.execute("SELECT * FROM conversation_members WHERE user_id=?", (user_id,)).fetchall()
        for m in mine:
            conv = conn.execute("SELECT * FROM conversations WHERE id=?", (m["conversation_id"],)).fetchone()
            _drop_member(conn, m["conversation_id"], user_id)
            if conv["kind"] == "group":
                _after_departure(conn, conv, m["role"] == "owner")
            elif not _member_rows(conn, conv["id"]):
                conn.execute("UPDATE conversations SET deleted_at=? WHERE id=?", (db.now(), conv["id"]))
        conn.execute("UPDATE messages SET sender_id=? WHERE sender_id=?", (DELETED_USER, user_id))
        if delete_messages:
            conn.execute("UPDATE messages SET body=NULL, payload=NULL, deleted_at=? WHERE sender_id=? AND kind<>'system' "
                         "AND deleted_at IS NULL", (db.now(), DELETED_USER))
        conn.execute("DELETE FROM poll_votes WHERE user_id=?", (user_id,))
        for poll in conn.execute("SELECT id,conversation_id FROM polls WHERE created_by=?", (user_id,)).fetchall():
            successor = conn.execute("SELECT user_id FROM conversation_members WHERE conversation_id=? ORDER BY role='owner' DESC,joined_at LIMIT 1",
                                     (poll["conversation_id"],)).fetchone()
            if successor:
                conn.execute("UPDATE polls SET created_by=? WHERE id=?", (successor["user_id"], poll["id"]))
            else:
                conn.execute("DELETE FROM poll_votes WHERE poll_id=?", (poll["id"],))
                conn.execute("DELETE FROM polls WHERE id=?", (poll["id"],))
        conn.execute("DELETE FROM message_reports WHERE reporter_id=? OR reported_id=?", (user_id, user_id))
    for m in mine:
        _notify(m["conversation_id"])


def export_data(user_id: int) -> dict:
    with db.connect() as conn:
        convs = conn.execute(
            "SELECT c.id, c.kind, c.name, m.joined_at FROM conversations c JOIN conversation_members m "
            "ON m.conversation_id=c.id WHERE m.user_id=? AND c.deleted_at IS NULL", (user_id,)).fetchall()
        sent = conn.execute("SELECT conversation_id, kind, body, payload, created_at FROM messages WHERE sender_id=? "
                            "AND deleted_at IS NULL AND kind<>'system' ORDER BY id", (user_id,)).fetchall()
        polls = conn.execute("SELECT p.id,p.conversation_id,p.question,p.options,p.status,p.created_at,p.closed_at,v.option_index "
                             "FROM polls p LEFT JOIN poll_votes v ON v.poll_id=p.id AND v.user_id=? "
                             "WHERE p.created_by=? OR v.user_id IS NOT NULL ORDER BY p.id", (user_id, user_id)).fetchall()
    return {"conversations": [{"id": c["id"], "kind": c["kind"], "name": c["name"], "joined_at": c["joined_at"]}
                              for c in convs],
            "messages_sent": [{"conversation_id": m["conversation_id"], "kind": m["kind"], "text": m["body"],
                               "place": json.loads(m["payload"])["card"]["place"]["name"] if m["payload"] else None,
                               "created_at": m["created_at"]} for m in sent],
            "polls": [{"id": p["id"], "conversation_id": p["conversation_id"], "question": p["question"],
                       "options": json.loads(p["options"]), "status": p["status"], "my_vote": p["option_index"],
                       "created_at": p["created_at"], "closed_at": p["closed_at"]} for p in polls]}
