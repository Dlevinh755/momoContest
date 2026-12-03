"""Thư viện video của từng user (user_videos). Video là nguồn gốc của các quán đã lưu.

jobs dùng chung cho mọi user nên một video không bao giờ bị trả tiền xử lý hai lần.
"""
import json
from pydantic import BaseModel

from ..core import db, urls
from ..extraction import jobs
from ..extraction.schema import Job
from . import shared


class LibraryItem(BaseModel):
    id: int
    url: str
    note: str | None = None
    created_at: str
    updated_at: str
    job: Job | None = None


def add_to_library(user_id: int, url: str, job_id: str) -> int:
    """Lưu link vào thư viện user. Gửi lại link cũ (kể cả đã xoá) thì cập nhật job và đưa lên đầu."""
    now = db.now()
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
                        updated_at=r["updated_at"], job=jobs.get_job(r["job_id"])) for r in rows]


def count_videos(user_id: int) -> int:
    with db.connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM user_videos WHERE user_id=? AND deleted_at IS NULL",
                            (user_id,)).fetchone()[0]


def remove_from_library(user_id: int, item_id: int) -> str | None:
    """Xoá mềm (giữ lại để agent biết user đã bỏ video này). Trả job_id hoặc None nếu không có."""
    with db._lock, db.connect() as conn:
        r = conn.execute("SELECT job_id FROM user_videos WHERE id=? AND user_id=? AND deleted_at IS NULL",
                         (item_id, user_id)).fetchone()
        if not r:
            return None
        conn.execute("UPDATE user_videos SET deleted_at=? WHERE id=?", (db.now(), item_id))
    shared.on_video_removed(user_id, item_id)
    return r["job_id"]


def set_note(user_id: int, item_id: int, note: str | None) -> bool:
    with db._lock, db.connect() as conn:
        return bool(conn.execute(
            "UPDATE user_videos SET note=?, updated_at=? WHERE id=? AND user_id=? AND deleted_at IS NULL",
            ((note or "").strip()[:500] or None, db.now(), item_id, user_id)).rowcount)


def owns_job(user_id: int, job_id: str) -> bool:
    with db.connect() as conn:
        return conn.execute("SELECT 1 FROM user_videos WHERE user_id=? AND job_id=? AND deleted_at IS NULL",
                            (user_id, job_id)).fetchone() is not None


def job_owner_ids(job_id: str) -> list[int]:
    """Những user đang có video của job này trong thư viện (để ghi event khi job xong)."""
    with db.connect() as conn:
        return [r["user_id"] for r in conn.execute(
            "SELECT DISTINCT user_id FROM user_videos WHERE job_id=? AND deleted_at IS NULL", (job_id,))]


def claim_unowned_jobs(user_id: int) -> int:
    """Gắn các job cũ (trước khi có đăng nhập) vào thư viện một user."""
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, url FROM jobs WHERE status IN ('done','partial') "
            "AND url_hash NOT IN (SELECT url_hash FROM user_videos WHERE user_id=?) ORDER BY created_at",
            (user_id,)).fetchall()
    for r in rows:
        add_to_library(user_id, r["url"], r["id"])
        shared.sync_job(r["id"])
    return len(rows)


def active_jobs(user_id: int) -> list[dict]:
    """Video đang chờ / đang xử lý trong thư viện của user (chỉ trạng thái)."""
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT j.id, j.status, j.stage, j.result FROM user_videos v JOIN jobs j ON j.id=v.job_id "
            "WHERE v.user_id=? AND v.deleted_at IS NULL AND j.status IN ('queued','running')", (user_id,)).fetchall()
    out = []
    for row in rows:
        item = {"id": row["id"], "status": row["status"], "stage": row["stage"]}
        if row["status"] == "running" and row["result"]:
            try:
                result = json.loads(row["result"])
                if result.get("provisional"):
                    item["preview"] = {"places": [{"name": p.get("name"), "address": p.get("resolved_address") or p.get("address")}
                                                     for p in result.get("places", []) if p.get("name")]}
            except (ValueError, TypeError):
                pass
        out.append(item)
    return out


def purge_jobs(job_ids: list[str], dry_run: bool = False) -> dict:
    """Xoá hẳn video (kể cả đã xoá mềm) của các job này khỏi thư viện mọi user, cùng quán chỉ đến từ chúng.
    Dùng để dọn dữ liệu hỏng; gọi TRƯỚC `jobs.delete_jobs`."""
    out = shared.purge_job_sources(job_ids, dry_run)
    out["library_videos"] = 0
    with db._lock:
        conn = db.connect()
        try:
            for chunk in db.chunks(job_ids):
                q = ",".join("?" * len(chunk))
                out["library_videos"] += conn.execute(
                    f"DELETE FROM user_videos WHERE job_id IN ({q})", chunk).rowcount
            conn.rollback() if dry_run else conn.commit()
        finally:
            conn.close()
    return out


def delete_user_data(user_id: int) -> None:
    """Xoá hẳn toàn bộ thư viện của user (quán đã lưu, rating, video, ghi chú)."""
    shared.delete_user_places(user_id)
    with db._lock, db.connect() as conn:
        conn.execute("DELETE FROM user_videos WHERE user_id=?", (user_id,))


def export_user_data(user_id: int) -> dict:
    with db.connect() as conn:
        videos = [dict(r) for r in conn.execute(
            "SELECT url, note, created_at AS saved_at, deleted_at AS removed_at FROM user_videos "
            "WHERE user_id=? ORDER BY id", (user_id,))]
    return {"videos": videos, "places": shared.export_places(user_id)}
