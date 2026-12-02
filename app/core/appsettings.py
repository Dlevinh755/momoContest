"""Cài đặt hệ thống đổi được lúc đang chạy (bảng app_settings); giá trị trong DB ghi đè mặc định từ .env."""
from . import db
from .config import get_settings


def get(key: str) -> str | None:
    with db.connect() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def put(key: str, value: str) -> None:
    with db._lock, db.connect() as conn:
        conn.execute("INSERT INTO app_settings(key,value,updated_at) VALUES(?,?,?) "
                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                     (key, value, db.now()))


SIGNUP_MODES = ("closed", "invite", "open")


def signup_mode() -> str:
    """closed = chỉ admin tạo tài khoản; invite = đăng ký được khi có link mời của người dùng; open = ai cũng đăng ký."""
    v = get("signup_mode")
    if v in SIGNUP_MODES:
        return v
    legacy = get("signup_enabled")  # công tắc hai trạng thái cũ
    enabled = get_settings().signup_enabled if legacy is None else legacy == "1"
    return "open" if enabled else "closed"


def set_signup_mode(mode: str) -> None:
    if mode not in SIGNUP_MODES:
        raise ValueError(f"mode phải thuộc {SIGNUP_MODES}")
    put("signup_mode", mode)


def signup_enabled() -> bool:
    """Ai cũng đăng ký được (không cần link mời)."""
    return signup_mode() == "open"


def set_signup_enabled(enabled: bool) -> None:
    set_signup_mode("open" if enabled else "closed")
