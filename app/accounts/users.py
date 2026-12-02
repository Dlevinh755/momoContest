"""Tài khoản, phiên đăng nhập và token một lần (mật khẩu scrypt, token băm sha256)."""
import hashlib
import hmac
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel

from ..core import db
from ..core.config import get_settings

SESSION_DAYS = 30
TOKEN_TTL = {"verify_email": timedelta(days=3), "reset_password": timedelta(hours=1)}
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")


class User(BaseModel):
    id: int
    username: str
    display_name: str | None = None
    is_admin: bool = False
    email: str | None = None
    email_verified: bool = False
    source: str = "admin"          # admin | signup
    created_at: str | None = None

    @property
    def can_use_ai(self) -> bool:
        """Tài khoản tự đăng ký phải xác minh email mới được gọi AI (Whisper/LLM tốn tiền)."""
        return self.is_admin or self.source != "signup" or self.email_verified

    @property
    def is_new(self) -> bool:
        """Tự đăng ký chưa đủ new_account_days ngày → hạn mức thấp hơn."""
        if self.source != "signup" or self.is_admin or not self.created_at:
            return False
        age = _now() - datetime.fromisoformat(self.created_at)
        return age < timedelta(days=get_settings().new_account_days)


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
    return User(id=r["id"], username=r["username"], display_name=r["display_name"], is_admin=bool(r["is_admin"]),
                email=r["email"], email_verified=bool(r["email_verified_at"]), source=r["source"],
                created_at=r["created_at"])


def normalize_email(email: str | None) -> str | None:
    e = (email or "").strip().lower()
    if not e:
        return None
    if len(e) > 254 or not _EMAIL.match(e):
        raise ValueError("email không hợp lệ")
    return e


def create_user(username: str, password: str, display_name: str | None = None, is_admin: bool = False,
                email: str | None = None, source: str = "admin", terms_accepted: bool = False) -> User:
    username = username.strip()
    if not (3 <= len(username) <= 32) or not username.replace("_", "").replace(".", "").isalnum():
        raise ValueError("username 3–32 ký tự, chỉ gồm chữ, số, '_' hoặc '.'")
    if len(password) < 8:
        raise ValueError("mật khẩu tối thiểu 8 ký tự")
    email = normalize_email(email)
    now = _now().isoformat()
    with db._lock, db.connect() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO users(username,password_hash,display_name,is_admin,created_at,email,source,"
                "terms_accepted_at) VALUES(?,?,?,?,?,?,?,?)",
                (username, hash_password(password), display_name, int(is_admin), now, email, source,
                 now if terms_accepted else None),
            )
        except sqlite3.IntegrityError as e:
            if "email" in str(e):
                raise ValueError("email này đã được dùng") from e
            raise ValueError(f"username '{username}' đã tồn tại") from e
        uid = cur.lastrowid
    return get_user(uid)


def get_user(user_id: int) -> User | None:
    with db.connect() as conn:
        r = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    return _row_to_user(r) if r else None


def get_by_email(email: str) -> User | None:
    with db.connect() as conn:
        r = conn.execute("SELECT * FROM users WHERE email=? COLLATE NOCASE AND disabled=0",
                         ((email or "").strip().lower(),)).fetchone()
    return _row_to_user(r) if r else None


def find_by_username(username: str) -> User | None:
    """Tìm đúng username (không phân biệt hoa thường), chỉ tài khoản đang hoạt động."""
    with db.connect() as conn:
        r = conn.execute("SELECT * FROM users WHERE username=? AND disabled=0", ((username or "").strip(),)).fetchone()
    return _row_to_user(r) if r else None


def public_profiles(ids: list[int]) -> dict[int, dict]:
    """Thông tin công khai tối thiểu (id, username, tên hiển thị) — dùng khi hiện người khác."""
    ids = list(set(ids))
    if not ids:
        return {}
    with db.connect() as conn:
        rows = conn.execute(f"SELECT id, username, display_name FROM users WHERE id IN ({','.join('?' * len(ids))})",
                            ids).fetchall()
    return {r["id"]: {"id": r["id"], "username": r["username"], "display_name": r["display_name"]} for r in rows}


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
            "SELECT id, username, display_name, is_admin, disabled, created_at, last_login_at, email, "
            "email_verified_at IS NOT NULL AS email_verified, source FROM users ORDER BY id")]


def update_flags(user_id: int, disabled: bool | None = None, is_admin: bool | None = None) -> bool:
    """Khoá/mở khoá hoặc cấp/thu quyền admin. Khoá thì đăng xuất mọi thiết bị."""
    with db._lock, db.connect() as conn:
        if conn.execute("SELECT 1 FROM users WHERE id=?", (user_id,)).fetchone() is None:
            return False
        if disabled is not None:
            conn.execute("UPDATE users SET disabled=? WHERE id=?", (int(disabled), user_id))
            if disabled:
                conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        if is_admin is not None:
            conn.execute("UPDATE users SET is_admin=? WHERE id=?", (int(is_admin), user_id))
    return True


def count_admins() -> int:
    with db.connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM users WHERE is_admin=1 AND disabled=0").fetchone()[0]


def authenticate(identifier: str, password: str) -> User | None:
    """Đăng nhập bằng username hoặc email."""
    ident = identifier.strip()
    with db.connect() as conn:
        if "@" in ident:
            r = conn.execute("SELECT * FROM users WHERE email=? COLLATE NOCASE AND disabled=0", (ident,)).fetchone()
        else:
            r = conn.execute("SELECT * FROM users WHERE username=? AND disabled=0", (ident,)).fetchone()
    if not r:
        verify_password(password, _DUMMY_HASH)
        return None
    return _row_to_user(r) if verify_password(password, r["password_hash"]) else None


def verify_user_password(user_id: int, password: str) -> bool:
    with db.connect() as conn:
        r = conn.execute("SELECT password_hash FROM users WHERE id=?", (user_id,)).fetchone()
    return bool(r) and verify_password(password, r["password_hash"])


def delete_user(user_id: int) -> None:
    """Xoá hẳn tài khoản, phiên và token. Dữ liệu của module khác do router gọi hàm xoá của module đó."""
    with db._lock, db.connect() as conn:
        conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        conn.execute("DELETE FROM user_tokens WHERE user_id=?", (user_id,))
        conn.execute("DELETE FROM users WHERE id=?", (user_id,))


def export_profile(user_id: int) -> dict:
    with db.connect() as conn:
        r = conn.execute("SELECT username, display_name, email, email_verified_at, source, created_at, "
                         "last_login_at, terms_accepted_at FROM users WHERE id=?", (user_id,)).fetchone()
    return dict(r) if r else {}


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


# ---------- token một lần: xác minh email, đặt lại mật khẩu ----------
def create_token(user_id: int, purpose: str) -> str:
    """Tạo token mới cho mục đích này (token cũ chưa dùng của cùng mục đích bị vô hiệu)."""
    token = secrets.token_urlsafe(32)
    now = _now()
    with db._lock, db.connect() as conn:
        conn.execute("UPDATE user_tokens SET used_at=? WHERE user_id=? AND purpose=? AND used_at IS NULL",
                     (now.isoformat(), user_id, purpose))
        conn.execute("INSERT INTO user_tokens(token_hash,user_id,purpose,created_at,expires_at) VALUES(?,?,?,?,?)",
                     (_token_hash(token), user_id, purpose, now.isoformat(), (now + TOKEN_TTL[purpose]).isoformat()))
    return token


def consume_token(token: str, purpose: str) -> int | None:
    """Dùng token (một lần, còn hạn). Trả user_id hoặc None."""
    now = _now().isoformat()
    with db._lock, db.connect() as conn:
        r = conn.execute("SELECT user_id FROM user_tokens WHERE token_hash=? AND purpose=? AND used_at IS NULL "
                         "AND expires_at > ?", (_token_hash(token or ""), purpose, now)).fetchone()
        if not r:
            return None
        conn.execute("UPDATE user_tokens SET used_at=? WHERE token_hash=?", (now, _token_hash(token)))
    return r["user_id"]


def mark_email_verified(user_id: int) -> None:
    with db._lock, db.connect() as conn:
        conn.execute("UPDATE users SET email_verified_at=COALESCE(email_verified_at, ?) WHERE id=?",
                     (_now().isoformat(), user_id))


def reset_password(user_id: int, password: str) -> None:
    """Đặt mật khẩu mới (đã chứng minh sở hữu email), đăng xuất mọi thiết bị."""
    if len(password) < 8:
        raise ValueError("mật khẩu tối thiểu 8 ký tự")
    with db._lock, db.connect() as conn:
        conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(password), user_id))
        conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
    mark_email_verified(user_id)
