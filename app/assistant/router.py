import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..accounts import users
from ..accounts.deps import logged_in
from ..core import budget, urls
from ..core.config import get_settings
from ..core.events import log_event, searches_today
from . import search

log = logging.getLogger("uvicorn.error")
router = APIRouter()


class SearchRequest(BaseModel):
    q: str = Field(min_length=2, max_length=300)


@router.post("/me/search")
def search_places(req: SearchRequest, user: users.User = Depends(logged_in)) -> dict:
    """Tìm quán trong thư viện bằng câu hỏi tự nhiên (lọc cứng + embedding + LLM rerank)."""
    if urls.has_link(req.q):
        # Giao diện đã tự chuyển sang lưu link; chặn thêm ở đây để không tốn một lần gọi AI vô nghĩa
        raise HTTPException(400, "Đây là link, không phải câu hỏi. Dán vào mục lưu quán để thêm video.")
    s = get_settings()
    if not user.is_admin and s.user_daily_searches > 0 and searches_today(user.id) >= s.user_daily_searches:
        raise HTTPException(429, f"Bạn đã tìm {s.user_daily_searches} lần hôm nay, thử lại ngày mai.")
    if budget.over_budget():
        log.warning("Đã chạm trần chi phí ngày %.2f USD — tạm dừng tìm kiếm", s.daily_budget_usd)
        raise HTTPException(503, "Hệ thống tạm ngưng tìm kiếm hôm nay, vui lòng thử lại ngày mai.")
    res = search.search(user.id, req.q.strip())
    log_event(user.id, "search", data={"q": req.q.strip(), "query": res["query"], "n": len(res["results"])})
    return res
