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


def update_job(job_id: str, status: str, result: Extraction | None = None, error: str | None = None,
               version: int | None = None) -> None:
    """`version` = phiên bản pipeline đã tạo kết quả (None: không đổi cột pipeline_version)."""
    with db._lock, db.connect() as conn:
        conn.execute(
            "UPDATE jobs SET status=?, result=?, error=?, updated_at=? WHERE id=?",
            (status, result.model_dump_json() if result else None, error, db.now(), job_id),
        )
        if version is not None:
            conn.execute("UPDATE jobs SET pipeline_version=? WHERE id=?", (version, job_id))


def save_provisional(job_id: str, extraction: Extraction) -> bool:
    """Lưu bản xem trước khi job còn chạy; không đổi trạng thái và không tác động job đã kết thúc."""
    preview = extraction.model_copy(update={"provisional": True})
    with db._lock, db.connect() as conn:
        return bool(conn.execute(
            "UPDATE jobs SET result=?, updated_at=? WHERE id=? AND status='running'",
            (preview.model_dump_json(), db.now(), job_id),
        ).rowcount)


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


def find_bad(include_review: bool = True) -> list[dict]:
    """Job đã kết thúc nhưng kết quả hỏng hoặc thiếu: lỗi (error / download_failed / partial), và nếu
    include_review thì cả job 'done' còn đánh dấu needs_review. Job đang chờ / đang chạy không bao giờ lọt vào đây."""
    with db.connect() as conn:
        rows = conn.execute("SELECT id, url, status, result FROM jobs "
                            "WHERE status IN ('error','download_failed','partial','done')").fetchall()
    out = []
    for r in rows:
        if r["status"] != "done":
            reason = "failed"
        else:
            try:
                needs_review = bool(r["result"] and json.loads(r["result"]).get("needs_review"))
                reason = "review" if needs_review and include_review else None
            except ValueError:  # 'done' mà result không đọc được: coi như hỏng
                reason = "failed"
        if reason:
            out.append({"id": r["id"], "url": r["url"], "status": r["status"], "reason": reason})
    return out


def find_stale(version: int, only: str = "fix", job_ids: list[str] | None = None) -> list[dict]:
    """Job đã xong bằng pipeline cũ hơn `version` và nên chạy lại. only: "review" (còn needs_review), "noaddr" (có quán
    chưa có địa chỉ), "fix" (một trong hai), "all". `job_ids` thu hẹp vào các job này. Không bao giờ trả job đang chạy."""
    with db.connect() as conn:
        rows = conn.execute("SELECT id, url, result, pipeline_version FROM jobs "
                            "WHERE status='done' AND pipeline_version < ? ORDER BY created_at", (version,)).fetchall()
    out = []
    for r in rows:
        if job_ids is not None and r["id"] not in job_ids:
            continue
        try:
            res = json.loads(r["result"]) if r["result"] else None
        except ValueError:
            res = None
        if not res or not res.get("places"):
            continue                                  # không có quán nào để cải thiện
        review = bool(res.get("needs_review"))
        noaddr = any(p.get("name") and not (p.get("address") or "").strip() for p in res["places"])
        if only == "all" or (only in ("review", "fix") and review) or (only in ("noaddr", "fix") and noaddr):
            out.append({"id": r["id"], "url": r["url"], "version": r["pipeline_version"],
                        "reason": "review" if review else "noaddr"})
    return out


def find_image_work(only_missing: bool = True) -> list[dict]:
    """Job `done` cần làm lại ảnh (xem reextract.recapture_images): `cover` = ảnh bìa còn là URL ngoài (có hạn, sẽ 403),
    `missing` = số quán của video nhiều quán chưa có ảnh riêng. only_missing=False: thêm mọi video nhiều quán (để chụp
    lại sau khi đổi cách chọn khung). Job không có ảnh bìa nào thì không liệt kê (không có gì để tải). Mới nhất trước."""
    with db.connect() as conn:
        rows = conn.execute("SELECT id, url, result FROM jobs WHERE status='done' ORDER BY created_at DESC").fetchall()
    out = []
    for r in rows:
        try:
            res = json.loads(r["result"]) if r["result"] else None
        except ValueError:
            continue
        res = res or {}
        named = [p for p in res.get("places") or [] if p.get("name")]
        multi = len(named) >= 2
        missing = sum(1 for p in named if not p.get("image")) if multi else 0
        thumb = res.get("thumbnail")
        cover = bool(thumb) and not str(thumb).startswith("/place-img/")
        if not (missing or cover or (multi and not only_missing)):
            continue
        out.append({"id": r["id"], "url": r["url"], "title": res.get("title"), "places": len(named),
                    "missing": missing, "cover": cover})
    return out


def delete_jobs(job_ids: list[str], dry_run: bool = False) -> dict:
    """Xoá hẳn job và metadata/transcript thô của chúng. Gọi SAU khi đã gỡ quán và thư viện trỏ vào các job này.
    dry_run chỉ đếm (giao dịch bị huỷ). Bảng calls (chi phí) được giữ lại để số liệu chi tiêu không đổi."""
    out = {"jobs": 0, "videos": 0}
    with db._lock:
        conn = db.connect()
        try:
            for chunk in db.chunks(job_ids):
                q = ",".join("?" * len(chunk))
                out["videos"] += conn.execute(f"DELETE FROM videos WHERE job_id IN ({q})", chunk).rowcount
                out["jobs"] += conn.execute(
                    f"DELETE FROM jobs WHERE id IN ({q}) AND status NOT IN ('queued','running')", chunk).rowcount
            conn.rollback() if dry_run else conn.commit()
        finally:
            conn.close()
    if not dry_run:
        from . import place_images   # import muộn: place_images kéo theo yt-dlp / ffmpeg helper
        place_images.remove_jobs(job_ids)
    return out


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
