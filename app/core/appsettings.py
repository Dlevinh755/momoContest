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


def signup_enabled() -> bool:
    v = get("signup_enabled")
    return get_settings().signup_enabled if v is None else v == "1"


def set_signup_enabled(enabled: bool) -> None:
    put("signup_enabled", "1" if enabled else "0")
