"""Tài khoản và phiên đăng nhập (mật khẩu scrypt, token phiên băm sha256)."""
import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel

from ..core import db

SESSION_DAYS = 30

class User(BaseModel):
    id: int
    username: str
    display_name: str | None = None
    is_admin: bool = False


def _now() -> datetime:
    return datetime.now(timezone.utc)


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
            "SELECT id, username, display_name, is_admin, disabled, created_at, last_login_at "
            "FROM users ORDER BY id")]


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
