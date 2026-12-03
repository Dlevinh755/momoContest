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
from datetime import datetime, timedelta, timezone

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


def _link_json(r: sqlite3.Row) -> dict:
    return {"url": r["url"], "platform": r["platform"], "kind": r["kind"], "status": r["status"],
            "added": r["added"], "already": r["already"], "skipped": r["skipped"], "error": r["error"]}


def _links_of(rows: list[sqlite3.Row]) -> dict[int, list[dict]]:
    """Trạng thái xử lý các link dán trong những tin này (một truy vấn cho cả trang tin nhắn)."""
    ids = [r["id"] for r in rows if r["kind"] == "text" and not r["deleted_at"]]
    if not ids:
        return {}
    with db.connect() as conn:
        found = conn.execute(f"SELECT * FROM chat_links WHERE message_id IN ({','.join('?' * len(ids))}) ORDER BY id",
                             ids).fetchall()
    out: dict[int, list[dict]] = {}
    for r in found:
        out.setdefault(r["message_id"], []).append(_link_json(r))
    return out


def _message(row: sqlite3.Row, profiles: dict[int, dict], links: list[dict] | None = None) -> dict:
    deleted = bool(row["deleted_at"])
    payload = json.loads(row["payload"]) if row["payload"] and not deleted else {}
    return {"id": row["id"], "conversation_id": row["conversation_id"], "kind": row["kind"],
            "sender": _profile(row["sender_id"], profiles), "text": None if deleted else row["body"],
            "card": payload.get("card"), "poll_id": payload.get("poll_id"), "poll_draft": payload.get("poll_draft"),
            "links": [] if deleted else (links or []),
            "created_at": row["created_at"], "deleted": deleted}


def _messages(rows: list[sqlite3.Row]) -> list[dict]:
    profiles = users.public_profiles([r["sender_id"] for r in rows if r["sender_id"]])
    links = _links_of(rows)
    return [_message(r, profiles, links.get(r["id"])) for r in rows]


def _card_name(payload: str | None) -> str | None:
    """Tên quán của một thẻ quán (payload có thể là của tin khác: bình chọn, bản nháp của bot)."""
    card = json.loads(payload).get("card") if payload else None
    return ((card or {}).get("place") or {}).get("name")


def _insert(conn: sqlite3.Connection, conv_id: int, sender_id: int | None, kind: str, body: str | None,
            payload: dict | None = None) -> int:
    return conn.execute(
        "INSERT INTO messages(conversation_id,sender_id,kind,body,payload,created_at) VALUES(?,?,?,?,?,?)",
        (conv_id, sender_id, kind, body, json.dumps(payload, ensure_ascii=False) if payload else None, db.now())).lastrowid


def _load(msg_id: int) -> dict:
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM messages WHERE id=?", (msg_id,)).fetchone()
    return _messages([row])[0]


def load_message(msg_id: int) -> dict:
    """Một tin theo id (kèm trạng thái link), cho nơi gọi cần trả lại bản mới nhất sau khi xử lý nền bắt đầu."""
    return _load(msg_id)


def _publish_message(msg_id: int, updated: bool = False) -> dict:
    """Phát tin mới tới các thành viên (trừ người đã chặn người gửi).
    `updated` = tin cũ vừa đổi (vd trạng thái link): sự kiện `message_updated` KHÔNG mang `id`, nếu không nó sẽ kéo
    Last-Event-ID của SSE lùi lại; client bỏ lỡ thì đồng bộ lại khi kết nối lại (như `places_updated`)."""
    msg = _load(msg_id)
    sender = (msg["sender"] or {}).get("id")
    targets = [uid for uid in _member_ids(msg["conversation_id"])
               if not sender or sender not in social.blocked_ids(uid)]
    event = {"type": "message_updated" if updated else "message", "conversation_id": msg["conversation_id"],
             "message": msg}
    if not updated:
        event["id"] = msg_id
    realtime.broker.publish(targets, event)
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


# ---------- thẻ quán trong cuộc trò chuyện (dùng cho bình chọn và MealMeal AI) ----------
def _key(shared_place_id: int | None, ref: int) -> tuple:
    """Khoá của một quán trong nhóm: id quán dùng chung, hoặc id tin chứa thẻ nếu quán không có id."""
    return ("p", shared_place_id) if shared_place_id is not None else ("m", ref)


def _removal_marks(conn: sqlite3.Connection, conv_id: int) -> dict[tuple, int]:
    """Quán đã bị gỡ khỏi danh sách nhóm: khoá -> id tin lớn nhất bị gỡ (thẻ có id lớn hơn là thẻ gửi lại, vẫn hiện)."""
    marks: dict[tuple, int] = {}
    for r in conn.execute("SELECT shared_place_id, message_id, upto_message_id FROM conversation_place_removals "
                          "WHERE conversation_id=?", (conv_id,)):
        k = ("p", r["shared_place_id"]) if r["shared_place_id"] is not None else ("m", r["message_id"])
        marks[k] = max(marks.get(k, 0), r["upto_message_id"])
    return marks


def _place_messages(conn: sqlite3.Connection, conv_id: int, hidden: set[int], with_removed: bool = False) -> list[dict]:
    """Mọi thẻ quán chưa xoá của cuộc trò chuyện, mới nhất trước (tin của người mà người xem đã chặn bị ẩn).
    Quán đã bị gỡ khỏi danh sách nhóm bị bỏ qua (trừ khi `with_removed`), nên bình chọn và MealMeal AI không thấy nó."""
    marks = {} if with_removed else _removal_marks(conn, conv_id)
    marks_sql = ",".join("?" * len(hidden))
    extra = f" AND COALESCE(sender_id,-1) NOT IN ({marks_sql})" if hidden else ""
    rows = conn.execute("SELECT id, sender_id, payload, created_at FROM messages WHERE conversation_id=? AND kind='place' "
                        f"AND deleted_at IS NULL{extra} ORDER BY id DESC", [conv_id, *hidden]).fetchall()
    out = []
    for r in rows:
        p = json.loads(r["payload"] or "{}")
        if not p.get("card"):
            continue
        if r["id"] <= marks.get(_key(p.get("shared_place_id"), r["id"]), 0):
            continue
        out.append({"ref": r["id"], "shared_place_id": p.get("shared_place_id"), "card": p["card"],
                    "sender_id": r["sender_id"], "sent_at": r["created_at"]})
    return out


def _distinct(places: list[dict]) -> list[dict]:
    """Mỗi quán một lần (lấy thẻ gửi gần nhất), dù được gửi nhiều lần."""
    seen, out = set(), []
    for p in places:
        key = _key(p["shared_place_id"], p["ref"])
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def group_places(user_id: int, conv_id: int) -> list[dict]:
    """Các quán đã gửi vào cuộc trò chuyện (để chọn vào bình chọn). `ref` = id tin nhắn chứa thẻ quán."""
    hidden = social.blocked_ids(user_id)
    with db.connect() as conn:
        _require_member(conn, conv_id, user_id)
        places = _distinct(_place_messages(conn, conv_id, hidden))
    profiles = users.public_profiles([p["sender_id"] for p in places if p["sender_id"]])
    return [{"ref": p["ref"], "card": p["card"], "sent_at": p["sent_at"],
             "sent_by": (profiles[p["sender_id"]]["display_name"] or profiles[p["sender_id"]]["username"])
             if p["sender_id"] in profiles else None} for p in places]


def remove_place(user_id: int, conv_id: int, ref: int) -> dict:
    """Gỡ một quán khỏi danh sách quán của nhóm (mọi thành viên đều gỡ được; chat 1-1 không có danh sách này).
    Tin nhắn thẻ quán vẫn nằm trong cuộc trò chuyện; gửi lại thẻ thì quán hiện lại. Bình chọn đang mở không đổi."""
    hidden = social.blocked_ids(user_id)
    with db._lock, db.connect() as conn:
        conv, _ = _require_member(conn, conv_id, user_id)
        if conv["kind"] != "group":
            raise ChatError(400, "Danh sách quán chỉ dùng trong nhóm.")
        card = next((p for p in _place_messages(conn, conv_id, hidden) if p["ref"] == ref), None)
        if not card:
            raise ChatError(404, "Không tìm thấy quán trong danh sách")
        key = _key(card["shared_place_id"], ref)
        # tính cả thẻ của người bị chặn (người gỡ không thấy) để chúng không tự hiện lại với người khác
        upto = max(p["ref"] for p in _place_messages(conn, conv_id, set(), with_removed=True)
                   if _key(p["shared_place_id"], p["ref"]) == key)
        conn.execute("INSERT INTO conversation_place_removals(conversation_id,shared_place_id,message_id,upto_message_id,"
                     "removed_by,removed_at) VALUES(?,?,?,?,?,?)",
                     (conv_id, card["shared_place_id"], None if card["shared_place_id"] is not None else ref,
                      upto, user_id, db.now()))
        name = (card["card"].get("place") or {}).get("name") or "một quán"
        mid = _system(conn, conv_id, f"{_name_of(user_id)} đã gỡ {name} khỏi danh sách quán")
    _publish_message(mid)
    realtime.broker.publish(_member_ids(conv_id), {"type": "places_updated", "conversation_id": conv_id, "removed_ref": ref})
    log_event(user_id, "chat_place_removed", data={"conversation_id": conv_id})
    return {"ok": True}


# ---------- MealMeal AI (tin của bot) ----------
BOT_MAX_PLACES = 40
BOT_MAX_TEXTS = 30
_BOT_FIELDS = ("name", "address", "district", "city", "category", "dishes", "price_range", "vibe_tags", "opening_hours")


def bot_context(user_id: int, conv_id: int) -> dict:
    """Dữ liệu MealMeal AI được đọc khi `user_id` gọi: thẻ quán của cuộc trò chuyện và ~30 tin chữ gần nhất.
    Không có gì ngoài cuộc trò chuyện này (không thư viện riêng, không ghi chú). Tin của người mà người gọi đã chặn bị ẩn."""
    hidden = social.blocked_ids(user_id)
    marks = ",".join("?" * len(hidden))
    extra = f" AND COALESCE(sender_id,-1) NOT IN ({marks})" if hidden else ""
    with db.connect() as conn:
        conv, _ = _require_member(conn, conv_id, user_id)
        places = _distinct(_place_messages(conn, conv_id, hidden))[:BOT_MAX_PLACES]
        texts = conn.execute("SELECT sender_id, body FROM messages WHERE conversation_id=? AND kind='text' "
                             f"AND deleted_at IS NULL{extra} ORDER BY id DESC LIMIT ?",
                             [conv_id, *hidden, BOT_MAX_TEXTS]).fetchall()
    profiles = users.public_profiles([x["sender_id"] for x in [*places, *texts] if x["sender_id"]])

    def who(uid: int | None) -> str:
        p = profiles.get(uid) if uid else None
        return (p["display_name"] or p["username"]) if p else "Ai đó"

    cards = []
    for p in places:
        c = p["card"]
        place = {k: c["place"].get(k) for k in _BOT_FIELDS if c["place"].get(k)}
        if c["place"].get("review"):
            place["review"] = c["place"]["review"][:300]
        cards.append({"ref": p["ref"], "sent_by": who(p["sender_id"]), "place": place,
                      **({"stars": c["stars"], "comment": c.get("comment")} if c.get("stars") else {})})
    return {"kind": conv["kind"], "name": conv["name"], "places": cards,
            "messages": [{"from": who(x["sender_id"]), "text": x["body"]} for x in reversed(texts)]}


def post_bot(conv_id: int, text: str, poll_draft: dict | None = None) -> dict:
    """Đăng một tin của MealMeal AI (công khai cho cả cuộc trò chuyện). Nơi gọi chịu trách nhiệm kiểm tra quyền và hạn mức.
    `poll_draft` = {question, refs, names}: bản nháp bình chọn, cần một thành viên bấm xác nhận mới thành bình chọn thật."""
    with db._lock, db.connect() as conn:
        _conv(conn, conv_id)
        mid = _insert(conn, conv_id, None, "bot", (text or "").strip()[:MAX_TEXT],
                      {"poll_draft": poll_draft} if poll_draft else None)
    return _publish_message(mid)


# ---------- bình chọn ----------
MAX_OPEN_POLLS = 5
MAX_QUESTION = 160
MAX_POLL_MINUTES = 7 * 24 * 60


def _parse_time(iso: str | None) -> datetime | None:
    try:
        t = datetime.fromisoformat(iso) if iso else None
    except ValueError:
        return None
    return t.replace(tzinfo=timezone.utc) if t and t.tzinfo is None else t


def _tally(conn: sqlite3.Connection, poll: sqlite3.Row) -> dict[int, int]:
    """Số phiếu từng lựa chọn. Người đã rời nhóm thì phiếu không còn được tính."""
    return {r["option_index"]: r["n"] for r in conn.execute(
        "SELECT v.option_index, COUNT(*) n FROM poll_votes v JOIN conversation_members m "
        "ON m.conversation_id=? AND m.user_id=v.user_id WHERE v.poll_id=? GROUP BY v.option_index",
        (poll["conversation_id"], poll["id"]))}


def _winners(options: list[dict], counts: dict[int, int]) -> list[int]:
    top = max(counts.values(), default=0)
    return [i for i in range(len(options)) if top and counts.get(i, 0) == top]


def _option_name(o: dict) -> str:
    return (o.get("card") or {}).get("place", {}).get("name") or "Quán"


def _close_locked(conn: sqlite3.Connection, poll: sqlite3.Row) -> int:
    """Đóng bình chọn (đang giữ db._lock) và ghi kết quả vào nhóm. Trả id tin hệ thống để phát sau khi commit."""
    conn.execute("UPDATE polls SET status='closed', closed_at=? WHERE id=?", (db.now(), poll["id"]))
    options = json.loads(poll["options"])
    counts = _tally(conn, poll)
    won = _winners(options, counts)
    top = counts.get(won[0], 0) if won else 0
    if not won:
        result = "Chưa có ai bình chọn."
    elif len(won) == 1:
        result = f"{_option_name(options[won[0]])} được chọn nhiều nhất ({top} phiếu)."
    else:
        result = (f"Hoà giữa {' và '.join(_option_name(options[i]) for i in won)} ({top} phiếu mỗi quán). "
                  "Cả nhóm cùng quyết nhé, hoặc bình chọn lại giữa các quán hoà.")
    detail = " · ".join(f"{_option_name(o)}: {counts.get(i, 0)}" for i, o in enumerate(options))
    return _system(conn, poll["conversation_id"], f"Bình chọn “{poll['question']}” đã đóng. {result} ({detail})")


def _close_due(conn: sqlite3.Connection, conv_id: int) -> list[tuple[int, int]]:
    """Đóng các bình chọn đã tới hạn giờ của cuộc trò chuyện (đang giữ db._lock). Trả [(id bình chọn, id tin hệ thống mới)]."""
    now = datetime.now(timezone.utc)
    mids = []
    for p in conn.execute("SELECT * FROM polls WHERE conversation_id=? AND status='open' AND closes_at IS NOT NULL",
                          (conv_id,)).fetchall():
        due = _parse_time(p["closes_at"])
        if due and due <= now:
            mids.append((p["id"], _close_locked(conn, p)))
    return mids


def _expire(conv_id: int) -> None:
    with db._lock, db.connect() as conn:
        mids = _close_due(conn, conv_id)
    for pid, mid in mids:
        _publish_message(mid)
        _notify_poll(conv_id, pid)


def _notify_poll(conv_id: int, poll_id: int) -> None:
    """Phát trạng thái mới của bình chọn tới cả nhóm ngay trong sự kiện (không kèm `my_vote`: client tự suy ra từ danh
    sách phiếu, vì ai chọn gì là công khai). Nhờ vậy mỗi lượt bỏ phiếu không bắt mọi thành viên phải tải lại."""
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM polls WHERE id=?", (poll_id,)).fetchone()
        poll = _poll_dict(conn, row, 0) if row else None
    if poll:
        realtime.broker.publish(_member_ids(conv_id), {"type": "poll_updated", "conversation_id": conv_id, "poll": poll})


def _get_poll_row(conn: sqlite3.Connection, conv_id: int, poll_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM polls WHERE id=? AND conversation_id=?", (poll_id, conv_id)).fetchone()
    if not row:
        raise ChatError(404, "Không tìm thấy bình chọn")
    return row


def _poll_dict(conn: sqlite3.Connection, poll: sqlite3.Row, user_id: int) -> dict:
    members = {m["user_id"] for m in _member_rows(conn, poll["conversation_id"])}
    votes = [v for v in conn.execute("SELECT option_index, user_id FROM poll_votes WHERE poll_id=? ORDER BY created_at",
                                     (poll["id"],)).fetchall() if v["user_id"] in members]
    profiles = users.public_profiles([v["user_id"] for v in votes] + [poll["created_by"]])
    options = json.loads(poll["options"])
    counts = _tally(conn, poll)
    won = _winners(options, counts) if poll["status"] != "open" else []
    creator = profiles.get(poll["created_by"])
    return {"id": poll["id"], "conversation_id": poll["conversation_id"], "created_by": poll["created_by"],
            "creator": (creator["display_name"] or creator["username"]) if creator else None,
            "question": poll["question"], "options": options, "status": poll["status"],
            "created_at": poll["created_at"], "closed_at": poll["closed_at"], "closes_at": poll["closes_at"],
            "draft_message_id": poll["draft_message_id"],
            "counts": [counts.get(i, 0) for i in range(len(options))], "winners": won, "tie": len(won) > 1,
            "votes": [{"option_index": v["option_index"], "user": profiles[v["user_id"]]}
                      for v in votes if v["user_id"] in profiles],
            "my_vote": next((v["option_index"] for v in votes if v["user_id"] == user_id), None)}


def create_poll(user_id: int, conv_id: int, question: str, refs: list[int], closes_in_minutes: int | None = None,
                draft_message_id: int | None = None) -> dict:
    """Tạo bình chọn trong nhóm từ 2–10 quán đã gửi vào nhóm (`refs` = id tin chứa thẻ quán, xem group_places).
    `draft_message_id`: bản nháp của MealMeal AI mà người này đang xác nhận (mỗi bản nháp chỉ dùng một lần)."""
    question = (question or "").strip()
    if not 1 <= len(question) <= MAX_QUESTION:
        raise ChatError(400, f"Câu hỏi bình chọn 1–{MAX_QUESTION} ký tự.")
    if closes_in_minutes is not None and not 1 <= closes_in_minutes <= MAX_POLL_MINUTES:
        raise ChatError(400, "Hạn bình chọn từ 1 phút đến 7 ngày.")
    hidden = social.blocked_ids(user_id)
    with db._lock, db.connect() as conn:
        conv, _ = _require_member(conn, conv_id, user_id)
        if conv["kind"] != "group":
            raise ChatError(400, "Bình chọn chỉ dùng trong nhóm.")
        due = _close_due(conn, conv_id)
        by_ref = {p["ref"]: p for p in _place_messages(conn, conv_id, hidden)}
        options, seen = [], set()
        for ref in dict.fromkeys(refs):
            p = by_ref.get(ref)
            if not p:
                raise ChatError(400, "Chỉ chọn được quán đã gửi vào nhóm.")
            key = _key(p["shared_place_id"], ref)
            if key not in seen:
                seen.add(key)
                options.append({"ref": ref, "shared_place_id": p["shared_place_id"], "card": p["card"]})
        if not 2 <= len(options) <= 10:
            raise ChatError(400, "Bình chọn cần từ 2 đến 10 quán khác nhau.")
        if conn.execute("SELECT COUNT(*) FROM polls WHERE conversation_id=? AND status='open'",
                        (conv_id,)).fetchone()[0] >= MAX_OPEN_POLLS:
            raise ChatError(409, f"Nhóm đang có {MAX_OPEN_POLLS} bình chọn mở, hãy đóng bớt trước.")
        if draft_message_id is not None:
            d = conn.execute("SELECT payload FROM messages WHERE id=? AND conversation_id=? AND kind='bot' "
                             "AND deleted_at IS NULL", (draft_message_id, conv_id)).fetchone()
            if not d or not json.loads(d["payload"] or "{}").get("poll_draft"):
                raise ChatError(404, "Không tìm thấy bản nháp bình chọn.")
            if conn.execute("SELECT 1 FROM polls WHERE draft_message_id=?", (draft_message_id,)).fetchone():
                raise ChatError(409, "Bản nháp này đã được dùng để tạo bình chọn.")
        closes_at = ((datetime.now(timezone.utc) + timedelta(minutes=closes_in_minutes)).isoformat()
                     if closes_in_minutes else None)
        pid = conn.execute(
            "INSERT INTO polls(conversation_id,created_by,question,options,created_at,closes_at,draft_message_id) "
            "VALUES(?,?,?,?,?,?,?)", (conv_id, user_id, question, json.dumps(options, ensure_ascii=False), db.now(),
                                      closes_at, draft_message_id)).lastrowid
        mid = _insert(conn, conv_id, None, "system", f"{_name_of(user_id)} đã tạo bình chọn: {question}", {"poll_id": pid})
    for _, m in due:
        _publish_message(m)
    _publish_message(mid)
    for p in [*(pid for pid, _ in due), pid]:
        _notify_poll(conv_id, p)
    log_event(user_id, "poll_created", data={"conversation_id": conv_id, "options": len(options),
                                             "from_draft": draft_message_id is not None})
    return get_poll(user_id, conv_id, pid)


def list_polls(user_id: int, conv_id: int) -> list[dict]:
    with db.connect() as conn:
        _require_member(conn, conv_id, user_id)
    _expire(conv_id)
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM polls WHERE conversation_id=? ORDER BY id DESC LIMIT 50", (conv_id,)).fetchall()
        return [_poll_dict(conn, r, user_id) for r in rows]


def get_poll(user_id: int, conv_id: int, poll_id: int) -> dict:
    with db.connect() as conn:
        _require_member(conn, conv_id, user_id)
    _expire(conv_id)
    with db.connect() as conn:
        return _poll_dict(conn, _get_poll_row(conn, conv_id, poll_id), user_id)


def vote_poll(user_id: int, conv_id: int, poll_id: int, option_index: int) -> dict:
    """Mỗi người một phiếu; đổi phiếu được cho đến khi bình chọn đóng. Ai chọn gì là công khai trong nhóm."""
    with db.connect() as conn:
        _require_member(conn, conv_id, user_id)
    _expire(conv_id)
    with db._lock, db.connect() as conn:
        poll = _get_poll_row(conn, conv_id, poll_id)
        if poll["status"] != "open":
            raise ChatError(409, "Bình chọn đã đóng.")
        if not 0 <= option_index < len(json.loads(poll["options"])):
            raise ChatError(400, "Lựa chọn không hợp lệ.")
        conn.execute("INSERT INTO poll_votes(poll_id,user_id,option_index,created_at) VALUES(?,?,?,?) "
                     "ON CONFLICT(poll_id,user_id) DO UPDATE SET option_index=excluded.option_index, created_at=excluded.created_at",
                     (poll_id, user_id, option_index, db.now()))
    _notify_poll(conv_id, poll_id)
    return get_poll(user_id, conv_id, poll_id)


def close_poll(user_id: int, conv_id: int, poll_id: int) -> dict:
    """Người tạo hoặc chủ nhóm đóng bình chọn; kết quả (người thắng hoặc hoà) được ghi vào nhóm."""
    with db.connect() as conn:
        _require_member(conn, conv_id, user_id)
    _expire(conv_id)
    mid = None
    with db._lock, db.connect() as conn:
        _, me = _require_member(conn, conv_id, user_id)
        poll = _get_poll_row(conn, conv_id, poll_id)
        if poll["created_by"] != user_id and me["role"] != "owner":
            raise ChatError(403, "Chỉ người tạo hoặc chủ nhóm được đóng bình chọn.")
        if poll["status"] == "open":
            mid = _close_locked(conn, poll)
    if mid:
        _publish_message(mid)
        _notify_poll(conv_id, poll_id)
    return get_poll(user_id, conv_id, poll_id)


def revote_poll(user_id: int, conv_id: int, poll_id: int) -> dict:
    """Hoà thì bất kỳ thành viên nào cũng tạo được bình chọn mới chỉ giữa các quán hoà."""
    with db.connect() as conn:
        _require_member(conn, conv_id, user_id)
    _expire(conv_id)
    with db._lock, db.connect() as conn:
        poll = _get_poll_row(conn, conv_id, poll_id)
        options = json.loads(poll["options"])
        won = _winners(options, _tally(conn, poll)) if poll["status"] != "open" else []
        if len(won) < 2:
            raise ChatError(400, "Chỉ bình chọn lại được khi đã đóng và có từ 2 quán hoà.")
        if conn.execute("SELECT COUNT(*) FROM polls WHERE conversation_id=? AND status='open'",
                        (conv_id,)).fetchone()[0] >= MAX_OPEN_POLLS:
            raise ChatError(409, f"Nhóm đang có {MAX_OPEN_POLLS} bình chọn mở, hãy đóng bớt trước.")
        question = f"{poll['question'][:MAX_QUESTION - 20]} (bình chọn lại)"
        pid = conn.execute("INSERT INTO polls(conversation_id,created_by,question,options,created_at) VALUES(?,?,?,?,?)",
                           (conv_id, user_id, question, json.dumps([options[i] for i in won], ensure_ascii=False),
                            db.now())).lastrowid
        mid = _insert(conn, conv_id, None, "system", f"{_name_of(user_id)} đã tạo bình chọn: {question}", {"poll_id": pid})
    _publish_message(mid)
    _notify_poll(conv_id, pid)
    return get_poll(user_id, conv_id, pid)


def send_place(user_id: int, conv_id: int, user_place_id: int, with_rating: bool = False) -> dict:
    snap = shared.chat_snapshot(user_id, user_place_id, with_rating)
    if not snap and shared.fill_address_from_pos(user_id, user_place_id):   # quán chỉ có vị trí: thử tra địa chỉ rồi chụp lại
        snap = shared.chat_snapshot(user_id, user_place_id, with_rating)
    if not snap:
        raise ChatError(409, "Quán này chưa có địa chỉ (chưa tra được từ vị trí) hoặc không còn trong thư viện của bạn. "
                             "Hãy mở quán, nhập địa chỉ rồi gửi lại.")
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
                "card": _card_name(m["payload"]),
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


# ---------- dọn dữ liệu (CLI `purge`) ----------
def purge(before: str | None = None, dry_run: bool = False) -> dict:
    """Xoá HẲN dữ liệu chat. Không có `before`: mọi cuộc trò chuyện, thành viên, tin nhắn, poll, báo cáo, link.
    Có `before` (ISO, vd '2026-12-01'): chỉ tin nhắn / poll tạo trước mốc đó (cuộc trò chuyện và thành viên giữ nguyên).
    dry_run chỉ đếm (giao dịch bị huỷ). Không phát SSE: client đang mở cần tải lại trang."""
    out = {"conversations": 0, "members": 0, "messages": 0, "polls": 0, "chat_links": 0, "reports": 0}
    with db._lock:
        conn = db.connect()
        try:
            if before is None:
                msg_filter, poll_filter, args = "", "", ()
            else:
                msg_filter, poll_filter, args = " WHERE created_at < ?", " WHERE created_at < ?", (before,)
            gone_msgs = f"SELECT id FROM messages{msg_filter}"
            gone_polls = f"SELECT id FROM polls{poll_filter}"
            conn.execute(f"DELETE FROM poll_votes WHERE poll_id IN ({gone_polls})", args)
            out["polls"] = conn.execute(f"DELETE FROM polls{poll_filter}", args).rowcount
            out["chat_links"] = conn.execute(f"DELETE FROM chat_links WHERE message_id IN ({gone_msgs})", args).rowcount
            out["reports"] = conn.execute(f"DELETE FROM message_reports WHERE message_id IN ({gone_msgs})",
                                          args).rowcount
            conn.execute("DELETE FROM conversation_place_removals" + ("" if before is None else " WHERE removed_at < ?"),
                         args)
            out["messages"] = conn.execute(f"DELETE FROM messages{msg_filter}", args).rowcount
            if before is None:
                out["members"] = conn.execute("DELETE FROM conversation_members").rowcount
                out["conversations"] = conn.execute("DELETE FROM conversations").rowcount
            conn.rollback() if dry_run else conn.commit()
        finally:
            conn.close()
    return out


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
        conn.execute("DELETE FROM chat_links WHERE user_id=?", (user_id,))
        conn.execute("UPDATE conversation_place_removals SET removed_by=? WHERE removed_by=?", (DELETED_USER, user_id))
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
                               "place": _card_name(m["payload"]),
                               "created_at": m["created_at"]} for m in sent],
            "polls": [{"id": p["id"], "conversation_id": p["conversation_id"], "question": p["question"],
                       "options": json.loads(p["options"]), "status": p["status"], "my_vote": p["option_index"],
                       "created_at": p["created_at"], "closed_at": p["closed_at"]} for p in polls]}
