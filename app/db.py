import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone

from . import urls
from .config import get_settings
from .schema import Extraction, Job

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    status TEXT NOT NULL,
    result TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS videos (
    url TEXT PRIMARY KEY,
    platform TEXT,
    video_id TEXT,
    metadata TEXT,
    transcript TEXT,
    stopped_at_tier INTEGER,
    job_id TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS places (
    place_id TEXT PRIMARY KEY,
    name TEXT,
    address TEXT,
    lat REAL,
    lon REAL,
    source TEXT
);
CREATE TABLE IF NOT EXISTS video_places (
    video_url TEXT NOT NULL,
    place_id TEXT,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS geo_cache (
    key TEXT PRIMARY KEY,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT,
    kind TEXT,
    model TEXT,
    tier INTEGER,
    cost_usd REAL,
    latency_ms INTEGER,
    created_at TEXT NOT NULL
);
"""

_lock = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    path = get_settings().db_path
    if path != ":memory:":
        from pathlib import Path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(jobs)")}
    if "url_hash" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN url_hash TEXT")
        for r in conn.execute("SELECT id, url FROM jobs").fetchall():
            conn.execute("UPDATE jobs SET url_hash=? WHERE id=?", (urls.url_hash(r["url"]), r["id"]))
    if "video_key" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN video_key TEXT")
    if "stage" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN stage TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_url_hash ON jobs(url_hash)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_video_key ON jobs(video_key)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_calls_created ON calls(created_at)")


def init_db() -> None:
    with _lock, connect() as conn:
        conn.executescript(SCHEMA)
        _migrate(conn)
        from .users import SCHEMA as USERS_SCHEMA  # import muộn: users.py import db
        from .search import SCHEMA as SEARCH_SCHEMA
        conn.executescript(USERS_SCHEMA)
        conn.executescript(SEARCH_SCHEMA)
        # Job đang chạy dở khi server tắt thì đánh dấu lỗi
        conn.execute(
            "UPDATE jobs SET status='error', error='server restarted', updated_at=? "
            "WHERE status IN ('queued','running')",
            (_now(),),
        )


def create_job(url: str) -> str:
    job_id = uuid.uuid4().hex[:12]
    now = _now()
    with _lock, connect() as conn:
        conn.execute(
            "INSERT INTO jobs(id,url,url_hash,status,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            (job_id, url, urls.url_hash(url), "queued", now, now),
        )
    return job_id


def set_stage(job_id: str | None, stage: str) -> None:
    """Bước đang chạy, để giao diện hiển thị tiến trình."""
    if not job_id:
        return
    with _lock, connect() as conn:
        conn.execute("UPDATE jobs SET stage=?, updated_at=? WHERE id=?", (stage, _now(), job_id))


def set_video_key(job_id: str, key: str) -> None:
    with _lock, connect() as conn:
        conn.execute("UPDATE jobs SET video_key=? WHERE id=?", (key, job_id))


def find_done_by_video_key(key: str, exclude_job: str | None = None) -> Job | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT id FROM jobs WHERE video_key=? AND status='done' AND id IS NOT ? "
            "ORDER BY created_at DESC LIMIT 1",
            (key, exclude_job),
        ).fetchone()
    return get_job(row["id"]) if row else None


def list_jobs(limit: int = 30) -> list[Job]:
    with connect() as conn:
        ids = [r["id"] for r in conn.execute(
            "SELECT id FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
    return [j for j in (get_job(i) for i in ids) if j]


def update_job(job_id: str, status: str, result: Extraction | None = None, error: str | None = None) -> None:
    with _lock, connect() as conn:
        conn.execute(
            "UPDATE jobs SET status=?, result=?, error=?, updated_at=? WHERE id=?",
            (status, result.model_dump_json() if result else None, error, _now(), job_id),
        )


def get_job(job_id: str) -> Job | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["result"] = Extraction.model_validate_json(d["result"]) if d["result"] else None
    return Job.model_validate(d)


def find_done_job(url: str) -> str | None:
    """Cache theo hash của URL đã chuẩn hoá. Không cache lỗi tải (thường chỉ tạm thời)."""
    with connect() as conn:
        row = conn.execute(
            "SELECT id FROM jobs WHERE url_hash=? AND status='done' "
            "ORDER BY created_at DESC LIMIT 1",
            (urls.url_hash(url),),
        ).fetchone()
    return row["id"] if row else None


def find_active_job(url: str) -> str | None:
    """Job cùng link đang chờ / đang chạy, để hai người gửi cùng lúc không bị tính tiền hai lần."""
    with connect() as conn:
        row = conn.execute(
            "SELECT id FROM jobs WHERE url_hash=? AND status IN ('queued','running') "
            "ORDER BY created_at DESC LIMIT 1",
            (urls.url_hash(url),),
        ).fetchone()
    return row["id"] if row else None


def log_call(job_id: str | None, kind: str, model: str, tier: int, cost_usd: float, latency_ms: int) -> None:
    with _lock, connect() as conn:
        conn.execute(
            "INSERT INTO calls(job_id,kind,model,tier,cost_usd,latency_ms,created_at) VALUES(?,?,?,?,?,?,?)",
            (job_id, kind, model, tier, cost_usd, latency_ms, _now()),
        )


def save_video(url: str, job_id: str, meta: dict, ex: Extraction) -> None:
    with _lock, connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO videos(url,platform,video_id,metadata,transcript,stopped_at_tier,job_id,created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (url, meta.get("platform"), meta.get("id"), json.dumps(meta, ensure_ascii=False),
             ex.transcript, ex.stopped_at_tier, job_id, _now()),
        )
        conn.execute("DELETE FROM video_places WHERE video_url=?", (url,))
        for p in ex.places:
            if p.place_id:
                conn.execute(
                    "INSERT OR IGNORE INTO places(place_id,name,address,lat,lon,source) VALUES(?,?,?,?,?,?)",
                    (p.place_id, p.resolved_name or p.name, p.resolved_address, p.lat, p.lon,
                     get_settings().resolver),
                )
            conn.execute(
                "INSERT INTO video_places(video_url,place_id,data) VALUES(?,?,?)",
                (url, p.place_id, p.model_dump_json()),
            )


def geo_cache_get(key: str) -> str | None:
    with connect() as conn:
        row = conn.execute("SELECT result FROM geo_cache WHERE key=?", (key,)).fetchone()
    return row["result"] if row else None


def geo_cache_put(key: str, result: str) -> None:
    with _lock, connect() as conn:
        conn.execute("INSERT OR REPLACE INTO geo_cache(key,result,created_at) VALUES(?,?,?)", (key, result, _now()))


def counts() -> tuple[int, int]:
    with connect() as conn:
        return (conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
                conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0])


def storage() -> str:
    """Dữ liệu có sống qua lần deploy sau không: persistent | ephemeral | local (không phải Railway)."""
    import os
    s = get_settings()
    if s.railway_volume_mount_path:
        return "persistent" if os.path.ismount(s.railway_volume_mount_path) else "ephemeral"
    return "ephemeral" if s.railway_project_id else "local"


def day_start_utc() -> str:
    """Mốc 0h hôm nay theo giờ địa phương (TZ_OFFSET_HOURS), đổi ra UTC ISO để so với created_at."""
    from datetime import timedelta
    off = timedelta(hours=get_settings().tz_offset_hours)
    local = datetime.now(timezone.utc) + off
    start_local = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return (start_local - off).isoformat()


def spent_today() -> float:
    """Tổng chi phí gọi model từ 0h hôm nay (bảng calls)."""
    with connect() as conn:
        row = conn.execute("SELECT COALESCE(SUM(cost_usd),0) AS s FROM calls WHERE created_at >= ?",
                           (day_start_utc(),)).fetchone()
    return float(row["s"])


def backup_to(path: str) -> str:
    """Sao lưu nhất quán (SQLite online backup API), an toàn khi server đang chạy."""
    from pathlib import Path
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
