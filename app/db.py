import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone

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
    conn = sqlite3.connect(get_settings().db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _lock, connect() as conn:
        conn.executescript(SCHEMA)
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
            "INSERT INTO jobs(id,url,status,created_at,updated_at) VALUES(?,?,?,?,?)",
            (job_id, url, "queued", now, now),
        )
    return job_id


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
    """Cache: link đã xử lý xong thì trả job cũ. Không cache lỗi tải (thường chỉ tạm thời)."""
    with connect() as conn:
        row = conn.execute(
            "SELECT id FROM jobs WHERE url=? AND status='done' "
            "ORDER BY created_at DESC LIMIT 1",
            (url,),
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
