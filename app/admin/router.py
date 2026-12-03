"""Màn hình quản trị: chi phí API, bật/tắt đăng ký mở, quản lý tài khoản. Chỉ admin."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from . import reextract_api

from ..accounts import users
from ..accounts.deps import admin_user
from ..chat import service as chat
from ..core import appsettings, budget
from ..core.config import get_settings
from ..core.events import log_event
from ..extraction import jobs, stats
from ..places import library
from ..social import service as social
from . import alerts  # noqa: F401  (đăng ký budget.spend_hook)

router = APIRouter(prefix="/admin")

router.include_router(reextract_api.router)


@router.get("/overview")
def overview(days: int = 7, _: users.User = Depends(admin_user)) -> dict:
    s = get_settings()
    days = min(max(days, 1), 31)
    spend = budget.spend_summary(days, platform_of=stats.platform_of)
    spend["jobs"] = stats.status_counts(budget.window_start(days))
    alerts.check()  # admin mở trang mà chưa có mail hôm nay (vd. vừa thêm email) thì gửi luôn
    return {
        "spend": spend,
        "warn": spend["warn"],
        "over_budget": spend["over"],
        "signup_open": appsettings.signup_enabled(),
        "signup_mode": appsettings.signup_mode(),
        "open_reports": len(social.list_reports(resolved=False)),
        "open_message_reports": len(chat.list_message_reports(resolved=False)),
        "user_limits": {"videos": s.user_daily_videos, "searches": s.user_daily_searches,
                        "new_videos": s.new_user_daily_videos, "new_searches": s.new_user_daily_searches,
                        "new_account_days": s.new_account_days},
        "users": len(users.list_users()),
        "jobs": jobs.count(),
    }


class SignupToggle(BaseModel):
    mode: str | None = Field(default=None, max_length=10)  # closed | invite | open
    open: bool | None = None                               # cách cũ: true = open, false = closed


@router.put("/signup")
def set_signup(req: SignupToggle, admin: users.User = Depends(admin_user)) -> dict:
    mode = req.mode or ("open" if req.open else "closed" if req.open is not None else None)
    if mode not in appsettings.SIGNUP_MODES:
        raise HTTPException(400, f"mode phải thuộc {list(appsettings.SIGNUP_MODES)}")
    appsettings.set_signup_mode(mode)
    log_event(admin.id, "signup_toggled", data={"mode": mode})
    return {"mode": mode, "open": mode == "open"}


@router.get("/reports")
def reports(resolved: bool = False, _: users.User = Depends(admin_user)) -> list[dict]:
    return social.list_reports(resolved)


@router.post("/reports/{report_id}/resolve", status_code=204)
def resolve_report(report_id: int, admin: users.User = Depends(admin_user)) -> None:
    if not social.resolve_report(report_id, admin.id):
        raise HTTPException(404, "không tìm thấy hoặc đã xử lý")
    log_event(admin.id, "report_resolved", data={"report_id": report_id})


@router.get("/message-reports")
def message_reports(resolved: bool = False, _: users.User = Depends(admin_user)) -> list[dict]:
    return chat.list_message_reports(resolved)


@router.post("/message-reports/{report_id}/resolve", status_code=204)
def resolve_message_report(report_id: int, admin: users.User = Depends(admin_user)) -> None:
    if not chat.resolve_message_report(report_id, admin.id):
        raise HTTPException(404, "không tìm thấy hoặc đã xử lý")
    log_event(admin.id, "message_report_resolved", data={"report_id": report_id})


@router.get("/users")
def list_users(_: users.User = Depends(admin_user)) -> list[dict]:
    return [{**u, "videos": library.count_videos(u["id"])} for u in users.list_users()]


class CreateUser(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)
    email: str | None = Field(default=None, max_length=254)
    display_name: str | None = Field(default=None, max_length=60)
    is_admin: bool = False


@router.post("/users", status_code=201)
def create_user(req: CreateUser, admin: users.User = Depends(admin_user)) -> users.User:
    """Admin tạo tài khoản (kể cả admin khác); tài khoản này được tin cậy, không cần xác minh email."""
    try:
        user = users.create_user(req.username, req.password, req.display_name, req.is_admin, email=req.email)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    log_event(admin.id, "user_created", data={"user_id": user.id, "is_admin": req.is_admin})
    return user


class UpdateUser(BaseModel):
    disabled: bool | None = None
    is_admin: bool | None = None


@router.patch("/users/{user_id}", status_code=204)
def update_user(user_id: int, req: UpdateUser, admin: users.User = Depends(admin_user)) -> None:
    if user_id == admin.id and (req.disabled or req.is_admin is False):
        raise HTTPException(400, "Không thể tự khoá hoặc tự bỏ quyền admin của chính mình.")
    if not users.update_flags(user_id, req.disabled, req.is_admin):
        raise HTTPException(404, "không tìm thấy")
    log_event(admin.id, "user_updated", data={"user_id": user_id, **req.model_dump(exclude_none=True)})
