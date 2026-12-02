import logging
import threading

from fastapi import APIRouter, Depends, HTTPException

from ..accounts.deps import Caller, caller, require_ai, video_limit
from ..core import budget, urls
from ..core.config import get_settings
from ..core.events import log_event, new_videos_today
from ..places import library, shared
from . import jobs, pipeline
from .schema import ExtractRequest, Job

log = logging.getLogger("uvicorn.error")
router = APIRouter()

_submit_lock = threading.Lock()


@router.post("/extract", status_code=202)
def extract(req: ExtractRequest, c: Caller = Depends(caller)) -> dict:
    with _submit_lock:  # kiểm tra + tạo job phải liền nhau, nếu không hai request cùng link tạo hai job
        return _extract(req, c)


def _extract(req: ExtractRequest, c: Caller) -> dict:
    # Link đang được xử lý cũng dùng chung job → không trả tiền lần hai. Phải hỏi job đang chạy TRƯỚC:
    # nếu hỏi ngược lại, job vừa xong giữa hai câu hỏi sẽ bị bỏ sót.
    if c.user:
        require_ai(c.user)
    platform = urls.platform_of(req.url)
    if not platform:
        raise HTTPException(400, "MealMeal chỉ lưu được link video TikTok, YouTube, Facebook.")
    active = jobs.find_active_job(req.url)
    job_id = active or jobs.find_done_job(req.url)
    cached = job_id is not None
    if not cached:
        # Video đã có kết quả thì luôn cho phép (không tốn tiền); chỉ giới hạn video mới
        s = get_settings()
        limit = video_limit(c.user) if c.user else 0
        if c.user and not c.user.is_admin and limit > 0 and new_videos_today(c.user.id) >= limit:
            raise HTTPException(429, f"Bạn đã gửi {limit} video mới hôm nay, thử lại ngày mai.")
        if budget.over_budget():
            log.warning("Đã chạm trần chi phí ngày %.2f USD — tạm dừng nhận video mới", s.daily_budget_usd)
            raise HTTPException(503, "Hệ thống tạm ngưng nhận video mới hôm nay, vui lòng thử lại ngày mai.")
        job_id = jobs.create_job(req.url)
        pipeline.submit(job_id, req.url)
    if c.user:
        library.add_to_library(c.user.id, req.url, job_id)
        # Job có thể đã xong (cache, hoặc xong trước khi dòng thư viện này được tạo): quán vào thư viện ngay.
        # Job còn chạy thì pipeline.run sẽ đồng bộ khi xong.
        shared.sync_job(job_id, resurrect=True)
        log_event(c.user.id, "video_submitted", job_id, {"url": req.url, "cached": cached, "platform": platform})
    return {"job_id": job_id, "cached": cached, "processing": active is not None or not cached}


@router.get("/jobs")
def list_jobs(limit: int = 30, c: Caller = Depends(caller)) -> list[Job]:
    """Toàn bộ job (admin / service). User thường dùng /me/videos."""
    if not c.can_see_all:
        raise HTTPException(403, "Chỉ admin")
    return jobs.list_jobs(min(max(limit, 1), 100))


@router.get("/jobs/{job_id}")
def get_job(job_id: str, c: Caller = Depends(caller)) -> Job:
    job = jobs.get_job(job_id)
    if not job or (not c.can_see_all and not library.owns_job(c.user.id, job_id)):
        raise HTTPException(404, "job not found")
    return job
