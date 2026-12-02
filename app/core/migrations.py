"""Migration SQL đánh số: core/sql/NNNN_tên.sql, chạy đúng một lần, ghi vào schema_migrations.

Quy tắc:
- Mỗi file chạy theo thứ tự số; file đã áp dụng không bao giờ được sửa — muốn đổi thì thêm file mới.
- Câu lệnh được tách và chạy từng câu trong MỘT transaction, nên file lỗi giữa chừng không để lại nửa schema.
- `0001_baseline.sql` toàn `IF NOT EXISTS`, nên DB đã có từ trước (chưa có schema_migrations) vẫn lên được.
"""
import re
import sqlite3
from pathlib import Path

from . import db, urls

DIR = Path(__file__).parent / "sql"


def _statements(sql: str) -> list[str]:
    """Tách script thành từng câu lệnh (đủ cho migration của dự án: không có trigger, không có ';' trong chuỗi)."""
    sql = re.sub(r"--[^\n]*", "", sql)
    return [s.strip() for s in sql.split(";") if s.strip()]


def _legacy_columns(conn: sqlite3.Connection) -> None:
    """DB tạo trước khi có migration: bảng jobs thiếu 3 cột sau. Bổ sung trước khi chạy baseline."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(jobs)")}
    if not cols:  # chưa có bảng jobs: DB mới, baseline sẽ tạo đủ cột
        return
    if "url_hash" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN url_hash TEXT")
        for r in conn.execute("SELECT id, url FROM jobs").fetchall():
            conn.execute("UPDATE jobs SET url_hash=? WHERE id=?", (urls.url_hash(r["url"]), r["id"]))
    if "video_key" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN video_key TEXT")
    if "stage" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN stage TEXT")


def files() -> list[Path]:
    return sorted(DIR.glob("[0-9][0-9][0-9][0-9]_*.sql"))


def applied(conn: sqlite3.Connection) -> set[str]:
    return {r["version"] for r in conn.execute("SELECT version FROM schema_migrations")}


def run() -> list[str]:
    """Áp dụng các migration chưa chạy; trả danh sách phiên bản vừa áp dụng."""
    done: list[str] = []
    conn = db.connect()
    conn.isolation_level = None  # tự điều khiển BEGIN/COMMIT
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations "
                     "(version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
        have = applied(conn)
        for f in files():
            version = f.stem
            if version in have:
                continue
            conn.execute("BEGIN")
            try:
                if version.startswith("0001_"):
                    _legacy_columns(conn)
                for stmt in _statements(f.read_text(encoding="utf-8")):
                    conn.execute(stmt)
                conn.execute("INSERT INTO schema_migrations(version, applied_at) VALUES(?,?)",
                             (version, db.now()))
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            done.append(version)
    finally:
        conn.close()
    return done
