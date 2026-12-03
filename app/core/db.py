"""Kết nối SQLite dùng chung. Mọi module ghi qua `_lock` + `connect()`; schema nằm trong migrations/*.sql."""
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from .config import get_settings

_lock = threading.Lock()


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def chunks(items, size: int = 500):
    """Cắt danh sách để `IN (?,?,...)` không vượt giới hạn số tham số của SQLite."""
    items = list(items)
    for i in range(0, len(items), size):
        yield items[i:i + size]


def connect() -> sqlite3.Connection:
    path = get_settings().db_path
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Áp dụng mọi migration còn thiếu (an toàn khi chạy lại)."""
    from . import migrations  # import muộn: migrations dùng db.connect
    with _lock:
        migrations.run()


def storage() -> str:
    """Dữ liệu có sống qua lần deploy sau không: persistent | ephemeral | local (không phải Railway)."""
    import os
    s = get_settings()
    if s.railway_volume_mount_path:
        return "persistent" if os.path.ismount(s.railway_volume_mount_path) else "ephemeral"
    return "ephemeral" if s.railway_project_id else "local"


def backup_to(path: str) -> str:
    """Sao lưu nhất quán (SQLite online backup API), an toàn khi server đang chạy."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    src = connect()
    dst = sqlite3.connect(path)
    try:
        with dst:
            src.backup(dst)
    finally:
        dst.close()
        src.close()
    return path
