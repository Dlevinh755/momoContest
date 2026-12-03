"""Nhận một link video và đưa vào hàng đợi trích xuất (dùng chung cho `POST /extract` và link dán vào chat).

Link đang được xử lý hoặc đã có kết quả thì dùng lại job (không tốn tiền lần hai). Video MỚI chịu hạn mức theo user
(`USER_DAILY_VIDEOS`) và trần chi phí ngày (`DAILY_BUDGET_USD`). Lỗi nghiệp vụ ném `SubmitError(status, message)`;
nơi gọi tự quyết định biến nó thành HTTP hay thành trạng thái hiện trên giao diện.
"""
import logging
import threading

from ..accounts import users
from ..accounts.deps import video_limit
from ..core import budget, urls
from ..core.config import get_settings
from ..core.events import log_event, new_videos_today
from ..places import library, shared
from . import jobs, pipeline

log = logging.getLogger("uvicorn.error")

_submit_lock = threading.Lock()


class SubmitError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def submit_url(user: users.User | None, url: str) -> dict:
    """→ {job_id, cached, processing}. `user` None = service caller (X-API-Key): không thêm vào thư viện nào."""
    url = urls.unwrap(url)   # link bọc của Facebook (l.facebook.com/l.php?u=...) → link thật
    with _submit_lock:  # kiểm tra + tạo job phải liền nhau, nếu không hai request cùng link tạo hai job
        return _submit(user, url)


def _submit(user: users.User | None, url: str) -> dict:
    # Link đang được xử lý cũng dùng chung job → không trả tiền lần hai. Phải hỏi job đang chạy TRƯỚC:
    # nếu hỏi ngược lại, job vừa xong giữa hai câu hỏi sẽ bị bỏ sót.
    if user and not user.can_use_ai:
        raise SubmitError(403, "Hãy xác minh email trước khi lưu video hoặc tìm quán (kiểm tra hộp thư của bạn).")
    platform = urls.platform_of(url)
    if not platform:
        raise SubmitError(400, "MealMeal chỉ lưu được link video TikTok, YouTube, Facebook.")
    active = jobs.find_active_job(url)
    job_id = active or jobs.find_done_job(url)
    cached = job_id is not None
    if not cached:
        # Video đã có kết quả thì luôn cho phép (không tốn tiền); chỉ giới hạn video mới
        s = get_settings()
        limit = video_limit(user) if user else 0
        if user and not user.is_admin and limit > 0 and new_videos_today(user.id) >= limit:
            raise SubmitError(429, f"Bạn đã gửi {limit} video mới hôm nay, thử lại ngày mai.")
        if budget.over_budget():
            log.warning("Đã chạm trần chi phí ngày %.2f USD — tạm dừng nhận video mới", s.daily_budget_usd)
            raise SubmitError(503, "Hệ thống tạm ngưng nhận video mới hôm nay, vui lòng thử lại ngày mai.")
        job_id = jobs.create_job(url)
        pipeline.submit(job_id, url)
    if user:
        library.add_to_library(user.id, url, job_id)
        # Job có thể đã xong (cache, hoặc xong trước khi dòng thư viện này được tạo): quán vào thư viện ngay.
        # Job còn chạy thì pipeline.run sẽ đồng bộ khi xong.
        shared.sync_job(job_id, resurrect=True)
        log_event(user.id, "video_submitted", job_id, {"url": url, "cached": cached, "platform": platform})
    return {"job_id": job_id, "cached": cached, "processing": active is not None or not cached}
