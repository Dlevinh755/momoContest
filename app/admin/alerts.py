"""Cảnh báo chi phí API sắp chạm trần: một email mỗi ngày tới các admin có email."""
import logging
import threading

from ..accounts import users
from ..core import appsettings, budget, mailer

log = logging.getLogger("uvicorn.error")

SENT_KEY = "budget_warn_sent_day"
_lock = threading.Lock()


def _recipients() -> list[str]:
    return [u["email"] for u in users.list_users() if u["is_admin"] and not u["disabled"] and u["email"]]


def check() -> bool:
    """Gửi email cảnh báo nếu chi hôm nay ≥ BUDGET_WARN_RATIO × trần và hôm nay chưa gửi. True nếu vừa gửi."""
    state = budget.warn_state()
    if not state["warn"]:
        return False
    day = budget.local_day()
    with _lock:
        if appsettings.get(SENT_KEY) == day:
            return False
        to = _recipients()
        if not to:  # không ai nhận được thì chưa đánh dấu: admin có email sau đó vẫn được báo trong ngày
            return False
        appsettings.put(SENT_KEY, day)
    pct = round(state["today"] / state["daily_cap"] * 100)
    status = "ĐÃ CHẠM TRẦN, video mới và tìm kiếm bị chặn" if state["over"] else f"đã chi {pct}% trần"
    subject = f"[MealMeal] Chi phí API hôm nay {status}"
    body = (f"Ngày {day}: đã chi ${state['today']:.4f} / trần ${state['daily_cap']:.2f} ({pct}%).\n"
            f"Ngưỡng cảnh báo: {round(state['warn_ratio'] * 100)}% (BUDGET_WARN_RATIO).\n"
            "Xem chi tiết ở Quản trị → Chi phí API. Email này chỉ gửi một lần mỗi ngày.")
    for addr in to:
        mailer.send(addr, subject, body)
    log.warning("Đã gửi cảnh báo chi phí tới %d admin", len(to))
    return True


budget.spend_hook = check
