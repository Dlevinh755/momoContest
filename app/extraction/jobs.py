"""Bảng jobs (kết quả trích xuất dùng chung cho mọi user) và videos (metadata thô, transcript)."""
import json
import uuid

from ..core import db, urls
from .messages import friendly_error
from .schema import Extraction, Job


def create_job(url: str) -> str:
    job_id = uuid.uuid4().hex[:12]
    now = db.now()
    with db._lock, db.connect() as conn:
        conn.execute(
            "INSERT INTO jobs(id,url,url_hash,status,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            (job_id, url, urls.url_hash(url), "queued", now, now),
        )
    return job_id


def set_stage(job_id: str | None, stage: str) -> None:
    """Bước đang chạy, để giao diện hiển thị tiến trình."""
    if not job_id:
        return
    with db._lock, db.connect() as conn:
        conn.execute("UPDATE jobs SET stage=?, updated_at=? WHERE id=?", (stage, db.now(), job_id))


def set_video_key(job_id: str, key: str) -> None:
    with db._lock, db.connect() as conn:
        conn.execute("UPDATE jobs SET video_key=? WHERE id=?", (key, job_id))


def find_done_by_video_key(key: str, exclude_job: str | None = None) -> Job | None:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT id FROM jobs WHERE video_key=? AND status='done' AND id IS NOT ? "
            "ORDER BY created_at DESC LIMIT 1",
            (key, exclude_job),
        ).fetchone()
    return get_job(row["id"]) if row else None


def list_jobs(limit: int = 30) -> list[Job]:
    with db.connect() as conn:
        ids = [r["id"] for r in conn.execute(
            "SELECT id FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
    return [j for j in (get_job(i) for i in ids) if j]


def update_job(job_id: str, status: str, result: Extraction | None = None, error: str | None = None) -> None:
    with db._lock, db.connect() as conn:
        conn.execute(
            "UPDATE jobs SET status=?, result=?, error=?, updated_at=? WHERE id=?",
            (status, result.model_dump_json() if result else None, error, db.now(), job_id),
        )


def get_job(job_id: str) -> Job | None:
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["result"] = Extraction.model_validate_json(d["result"]) if d["result"] else None
    d["error_message"] = friendly_error(d["status"], d["error"], bool(d["result"] and d["result"].needs_review))
    return Job.model_validate(d)


def find_done_job(url: str) -> str | None:
    """Cache theo hash của URL đã chuẩn hoá. Không cache lỗi tải (thường chỉ tạm thời)."""
    with db.connect() as conn:
        row = conn.execute(
            "SELECT id FROM jobs WHERE url_hash=? AND status='done' "
            "ORDER BY created_at DESC LIMIT 1",
            (urls.url_hash(url),),
        ).fetchone()
    return row["id"] if row else None


def find_active_job(url: str) -> str | None:
    """Job cùng link đang chờ / đang chạy, để hai người gửi cùng lúc không bị tính tiền hai lần."""
    with db.connect() as conn:
        row = conn.execute(
            "SELECT id FROM jobs WHERE url_hash=? AND status IN ('queued','running') "
            "ORDER BY created_at DESC LIMIT 1",
            (urls.url_hash(url),),
        ).fetchone()
    return row["id"] if row else None


def fail_stale() -> None:
    """Job đang chạy dở khi server tắt thì đánh dấu lỗi (gọi lúc khởi động)."""
    with db._lock, db.connect() as conn:
        conn.execute(
            "UPDATE jobs SET status='error', error='server restarted', updated_at=? "
            "WHERE status IN ('queued','running')",
            (db.now(),),
        )


def count() -> int:
    with db.connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]


def save_video(url: str, job_id: str, meta: dict, ex: Extraction) -> None:
    with db._lock, db.connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO videos(url,platform,video_id,metadata,transcript,stopped_at_tier,job_id,created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (url, meta.get("platform"), meta.get("id"), json.dumps(meta, ensure_ascii=False),
             ex.transcript, ex.stopped_at_tier, job_id, db.now()),
        )


def video_metadata(job_id: str) -> dict:
    """Metadata thô đã lưu của video do job này xử lý (dùng cho enrich). Rỗng nếu chưa có."""
    with db.connect() as conn:
        row = conn.execute("SELECT metadata FROM videos WHERE job_id=?", (job_id,)).fetchone()
    return json.loads(row["metadata"]) if row and row["metadata"] else {}
