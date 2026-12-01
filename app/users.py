"""Tài khoản, phiên đăng nhập, thư viện video của từng user và nhật ký hành vi.

Thiết kế cho cá nhân hoá sau này:
- jobs (kết quả trích xuất) dùng chung cho mọi user → không trả tiền xử lý một video hai lần.
- user_videos = thư viện riêng của từng user (link nào, lưu lúc nào, ghi chú).
- user_events = nhật ký hành vi (gửi link, xem kết quả, mở Maps, xoá…) để AI agent học sở thích.
  Mỗi event có type + job_id + data JSON tự do; thêm loại event mới không cần đổi schema.
"""
import hashlib
import hmac
import json
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel

from . import db, urls
from .schema import Job

SESSION_DAYS = 30

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    display_name TEXT,
    is_admin INTEGER NOT NULL DEFAULT 0,
    disabled INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    last_login_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    user_agent TEXT
);
CREATE TABLE IF NOT EXISTS user_videos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    url TEXT NOT NULL,
    url_hash TEXT NOT NULL,
    job_id TEXT NOT NULL,
    note TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT,
    UNIQUE(user_id, url_hash)
);
CREATE INDEX IF NOT EXISTS idx_user_videos_user ON user_videos(user_id, updated_at);
CREATE TABLE IF NOT EXISTS user_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    type TEXT NOT NULL,
    job_id TEXT,
    data TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_user_events_user ON user_events(user_id, created_at);
"""

# Event client được phép gửi lên qua POST /me/events (event phía server ghi trực tiếp)
CLIENT_EVENTS = {"result_viewed", "maps_opened", "place_copied", "transcript_opened", "source_opened", "details_opened"}


class User(BaseModel):
    id: int
    username: str
    display_name: str | None = None
    is_admin: bool = False


class LibraryItem(BaseModel):
    id: int
    url: str
    note: str | None = None
    created_at: str
    updated_at: str
    job: Job | None = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def init() -> None:
    with db._lock, db.connect() as conn:
        conn.executescript(SCHEMA)


# ---------- mật khẩu (scrypt, thư viện chuẩn) ----------
_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${h.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, h = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(bytes.fromhex(h)))
        return hmac.compare_digest(got.hex(), h)
    except (ValueError, TypeError):
        return False


# Băm giả để thời gian phản hồi giống nhau khi username không tồn tại (chống dò username)
_DUMMY_HASH = hash_password(secrets.token_hex(8))


# ---------- user ----------
def _row_to_user(r: sqlite3.Row) -> User:
    return User(id=r["id"], username=r["username"], display_name=r["display_name"], is_admin=bool(r["is_admin"]))


def create_user(username: str, password: str, display_name: str | None = None, is_admin: bool = False) -> User:
    username = username.strip()
    if not (3 <= len(username) <= 32) or not username.replace("_", "").replace(".", "").isalnum():
        raise ValueError("username 3–32 ký tự, chỉ gồm chữ, số, '_' hoặc '.'")
    if len(password) < 8:
        raise ValueError("mật khẩu tối thiểu 8 ký tự")
    with db._lock, db.connect() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO users(username,password_hash,display_name,is_admin,created_at) VALUES(?,?,?,?,?)",
                (username, hash_password(password), display_name, int(is_admin), _now().isoformat()),
            )
        except sqlite3.IntegrityError as e:
            raise ValueError(f"username '{username}' đã tồn tại") from e
        uid = cur.lastrowid
    return User(id=uid, username=username, display_name=display_name, is_admin=is_admin)


def set_password(username: str, password: str) -> None:
    if len(password) < 8:
        raise ValueError("mật khẩu tối thiểu 8 ký tự")
    with db._lock, db.connect() as conn:
        n = conn.execute("UPDATE users SET password_hash=? WHERE username=?",
                         (hash_password(password), username)).rowcount
        # Đổi mật khẩu thì đăng xuất mọi thiết bị
        conn.execute("DELETE FROM sessions WHERE user_id=(SELECT id FROM users WHERE username=?)", (username,))
    if not n:
        raise ValueError(f"không có user '{username}'")


def list_users() -> list[dict]:
    with db.connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT u.id, u.username, u.display_name, u.is_admin, u.disabled, u.created_at, u.last_login_at, "
            "(SELECT COUNT(*) FROM user_videos v WHERE v.user_id=u.id AND v.deleted_at IS NULL) AS videos "
            "FROM users u ORDER BY u.id")]


def authenticate(username: str, password: str) -> User | None:
    with db.connect() as conn:
        r = conn.execute("SELECT * FROM users WHERE username=? AND disabled=0", (username.strip(),)).fetchone()
    if not r:
        verify_password(password, _DUMMY_HASH)
        return None
    return _row_to_user(r) if verify_password(password, r["password_hash"]) else None


# ---------- session ----------
def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(user: User, user_agent: str | None = None) -> str:
    token = secrets.token_urlsafe(32)
    now = _now()
    with db._lock, db.connect() as conn:
        conn.execute(
            "INSERT INTO sessions(token_hash,user_id,created_at,expires_at,user_agent) VALUES(?,?,?,?,?)",
            (_token_hash(token), user.id, now.isoformat(), (now + timedelta(days=SESSION_DAYS)).isoformat(),
             (user_agent or "")[:200]),
        )
        conn.execute("UPDATE users SET last_login_at=? WHERE id=?", (now.isoformat(), user.id))
        conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now.isoformat(),))
    return token


def user_from_session(token: str | None) -> User | None:
    if not token:
        return None
    with db.connect() as conn:
        r = conn.execute(
            "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id "
            "WHERE s.token_hash=? AND s.expires_at > ? AND u.disabled=0",
            (_token_hash(token), _now().isoformat()),
        ).fetchone()
    return _row_to_user(r) if r else None


def delete_session(token: str | None) -> None:
    if token:
        with db._lock, db.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash=?", (_token_hash(token),))


# ---------- thư viện ----------
def add_to_library(user_id: int, url: str, job_id: str) -> int:
    """Lưu link vào thư viện user. Gửi lại link cũ (kể cả đã xoá) thì cập nhật job và đưa lên đầu."""
    now = _now().isoformat()
    with db._lock, db.connect() as conn:
        conn.execute(
            "INSERT INTO user_videos(user_id,url,url_hash,job_id,created_at,updated_at) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(user_id,url_hash) DO UPDATE SET job_id=excluded.job_id, url=excluded.url, "
            "updated_at=excluded.updated_at, deleted_at=NULL",
            (user_id, url, urls.url_hash(url), job_id, now, now),
        )
        return conn.execute("SELECT id FROM user_videos WHERE user_id=? AND url_hash=?",
                            (user_id, urls.url_hash(url))).fetchone()["id"]


def list_library(user_id: int, limit: int = 50, offset: int = 0) -> list[LibraryItem]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM user_videos WHERE user_id=? AND deleted_at IS NULL "
            "ORDER BY updated_at DESC LIMIT ? OFFSET ?",
            (user_id, limit, offset),
        ).fetchall()
    return [LibraryItem(id=r["id"], url=r["url"], note=r["note"], created_at=r["created_at"],
                        updated_at=r["updated_at"], job=db.get_job(r["job_id"])) for r in rows]


def remove_from_library(user_id: int, item_id: int) -> str | None:
    """Xoá mềm (giữ lại để agent biết user đã bỏ video này). Trả job_id hoặc None nếu không có."""
    with db._lock, db.connect() as conn:
        r = conn.execute("SELECT job_id FROM user_videos WHERE id=? AND user_id=? AND deleted_at IS NULL",
                         (item_id, user_id)).fetchone()
        if not r:
            return None
        conn.execute("UPDATE user_videos SET deleted_at=? WHERE id=?", (_now().isoformat(), item_id))
        return r["job_id"]


def set_note(user_id: int, item_id: int, note: str | None) -> bool:
    with db._lock, db.connect() as conn:
        return bool(conn.execute(
            "UPDATE user_videos SET note=?, updated_at=? WHERE id=? AND user_id=? AND deleted_at IS NULL",
            ((note or "").strip()[:500] or None, _now().isoformat(), item_id, user_id)).rowcount)


def owns_job(user_id: int, job_id: str) -> bool:
    with db.connect() as conn:
        return conn.execute("SELECT 1 FROM user_videos WHERE user_id=? AND job_id=? AND deleted_at IS NULL",
                            (user_id, job_id)).fetchone() is not None


def claim_unowned_jobs(user_id: int) -> int:
    """Gắn các job cũ (trước khi có đăng nhập) vào thư viện một user."""
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, url FROM jobs WHERE status IN ('done','partial') "
            "AND url_hash NOT IN (SELECT url_hash FROM user_videos WHERE user_id=?) ORDER BY created_at",
            (user_id,)).fetchall()
    for r in rows:
        add_to_library(user_id, r["url"], r["id"])
    return len(rows)


# ---------- nhật ký hành vi ----------
def log_event(user_id: int, type_: str, job_id: str | None = None, data: dict | None = None) -> None:
    with db._lock, db.connect() as conn:
        conn.execute(
            "INSERT INTO user_events(user_id,type,job_id,data,created_at) VALUES(?,?,?,?,?)",
            (user_id, type_, job_id, json.dumps(data, ensure_ascii=False) if data else None, _now().isoformat()),
        )


def active_jobs(user_id: int) -> list[dict]:
    """Video đang chờ / đang xử lý trong thư viện của user (chỉ trạng thái)."""
    with db.connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT j.id, j.status, j.stage FROM user_videos v JOIN jobs j ON j.id=v.job_id "
            "WHERE v.user_id=? AND v.deleted_at IS NULL AND j.status IN ('queued','running')", (user_id,))]


def searches_today(user_id: int) -> int:
    with db.connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM user_events WHERE user_id=? AND type='search' AND created_at >= ?",
                            (user_id, db.day_start_utc())).fetchone()[0]


def new_videos_today(user_id: int) -> int:
    """Số video MỚI (không tính video đã có sẵn kết quả) user gửi từ 0h hôm nay."""
    with db.connect() as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM user_events WHERE user_id=? AND type='video_submitted' "
            "AND created_at >= ? AND json_extract(data, '$.cached') = 0",
            (user_id, db.day_start_utc())).fetchone()[0]
