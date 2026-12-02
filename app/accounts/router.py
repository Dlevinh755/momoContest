import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..core import appsettings, mailer, ratelimit
from ..core.config import get_settings
from ..core.events import delete_user_events, export_events, log_event
from ..chat import service as chat
from ..lists import service as lists
from ..places import library
from ..social import service as social
from . import users
from .deps import COOKIE, logged_in

log = logging.getLogger("uvicorn.error")
router = APIRouter()


def _set_cookie(request: Request, response: Response, user: users.User) -> None:
    token = users.create_session(user, request.headers.get("user-agent"))
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(COOKIE, token, max_age=users.SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=secure, path="/")


def _ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def _link(path: str, token: str) -> str:
    return f"{get_settings().app_url.rstrip('/')}/?{path}={token}"


def _send_verification(user: users.User) -> None:
    token = users.create_token(user.id, "verify_email")
    mailer.send(user.email, "Xác minh email MealMeal",
                f"Chào {user.display_name or user.username},\n\nBấm vào link sau để xác minh email và bắt đầu "
                f"lưu quán (hiệu lực 3 ngày):\n{_link('verify', token)}\n\nNếu bạn không đăng ký MealMeal, "
                "hãy bỏ qua email này.")


class LoginRequest(BaseModel):
    username: str = Field(max_length=254)  # username hoặc email
    password: str = Field(max_length=256)


@router.post("/auth/login")
def login(req: LoginRequest, request: Request, response: Response) -> users.User:
    ratelimit.check(f"login:{_ip(request)}", 10)  # chống dò mật khẩu
    user = users.authenticate(req.username, req.password)
    if not user:
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
    _set_cookie(request, response, user)
    log_event(user.id, "login")
    return user


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    users.delete_session(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")


@router.get("/auth/me")
def me(user: users.User = Depends(logged_in)) -> users.User:
    return user


# ---------- đăng ký mở ----------
@router.get("/auth/signup-status")
def signup_status() -> dict:
    mode = appsettings.signup_mode()
    return {"open": mode == "open", "mode": mode}


class SignupRequest(BaseModel):
    email: str = Field(max_length=254)
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)
    display_name: str | None = Field(default=None, max_length=60)
    accept_terms: bool = False
    invite: str | None = Field(default=None, max_length=64)  # mã mời của một người dùng


@router.post("/auth/signup", status_code=201)
def signup(req: SignupRequest, request: Request, response: Response) -> users.User:
    mode = appsettings.signup_mode()
    inviter = social.inviter_of(req.invite) if req.invite else None
    if mode == "closed":
        raise HTTPException(403, "Đăng ký đang đóng. Hãy thử lại sau.")
    if mode == "invite" and not inviter:
        raise HTTPException(403, "Hiện chỉ đăng ký được khi có link mời của bạn bè.")
    ratelimit.check(f"signup:{_ip(request)}", get_settings().signup_per_ip_per_hour, window=3600)
    if not req.accept_terms:
        raise HTTPException(400, "Bạn cần đồng ý Điều khoản sử dụng và Chính sách quyền riêng tư.")
    try:
        if not users.normalize_email(req.email):
            raise ValueError("cần nhập email")
        user = users.create_user(req.username, req.password, (req.display_name or "").strip() or None,
                                 email=req.email, source="signup", terms_accepted=True)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if inviter:  # đăng ký qua link mời → thành bạn với người mời
        try:
            social.accept_invite(user.id, req.invite)
        except social.SocialError:
            pass
    _send_verification(user)
    _set_cookie(request, response, user)
    log_event(user.id, "signup", data={"invited_by": inviter["id"]} if inviter else None)
    return user


class TokenRequest(BaseModel):
    token: str = Field(max_length=200)


@router.post("/auth/verify", status_code=204)
def verify(req: TokenRequest) -> None:
    uid = users.consume_token(req.token, "verify_email")
    if uid is None:
        raise HTTPException(400, "Link xác minh không hợp lệ hoặc đã hết hạn. Hãy gửi lại email xác minh.")
    users.mark_email_verified(uid)
    log_event(uid, "email_verified")


@router.post("/auth/resend-verification", status_code=204)
def resend_verification(user: users.User = Depends(logged_in)) -> None:
    if user.email_verified or not user.email:
        return
    ratelimit.check(f"resend:{user.id}", 3, window=3600)
    _send_verification(user)


class ForgotRequest(BaseModel):
    email: str = Field(max_length=254)


@router.post("/auth/forgot-password", status_code=204)
def forgot_password(req: ForgotRequest, request: Request) -> None:
    """Luôn trả 204 dù email có tồn tại hay không (không cho dò tài khoản)."""
    ratelimit.check(f"forgot:{_ip(request)}", 5, window=3600)
    user = users.get_by_email(req.email)
    if user is None:
        return
    ratelimit.check(f"forgot-user:{user.id}", 3, window=3600)
    token = users.create_token(user.id, "reset_password")
    mailer.send(user.email, "Đặt lại mật khẩu MealMeal",
                f"Bấm vào link sau để đặt mật khẩu mới (hiệu lực 1 giờ):\n{_link('reset', token)}\n\n"
                "Nếu không phải bạn yêu cầu, hãy bỏ qua email này; mật khẩu hiện tại vẫn giữ nguyên.")


class ResetRequest(BaseModel):
    token: str = Field(max_length=200)
    password: str = Field(max_length=256)


@router.post("/auth/reset-password", status_code=204)
def reset_password(req: ResetRequest, request: Request) -> None:
    ratelimit.check(f"reset:{_ip(request)}", 10, window=3600)
    if len(req.password) < 8:
        raise HTTPException(400, "Mật khẩu tối thiểu 8 ký tự")
    uid = users.consume_token(req.token, "reset_password")
    if uid is None:
        raise HTTPException(400, "Link đặt lại mật khẩu không hợp lệ hoặc đã hết hạn.")
    users.reset_password(uid, req.password)
    log_event(uid, "password_reset")


# ---------- dữ liệu cá nhân: tải về và xoá ----------
@router.get("/me/export")
def export_data(user: users.User = Depends(logged_in)) -> JSONResponse:
    data = {"exported_at": datetime.now().isoformat(timespec="seconds"), "account": users.export_profile(user.id),
            **library.export_user_data(user.id), "social": social.export_data(user.id), "lists": lists.export_data(user.id), "chat": chat.export_data(user.id), "events": export_events(user.id)}
    return JSONResponse(data, headers={
        "Content-Disposition": f'attachment; filename="mealmeal-{user.username}-{datetime.now():%Y%m%d}.json"'})


class DeleteAccountRequest(BaseModel):
    password: str = Field(max_length=256)
    delete_messages: bool = False  # xoá luôn nội dung chữ và thẻ quán trong tin nhắn đã gửi


@router.delete("/me/account", status_code=204)
def delete_account(req: DeleteAccountRequest, response: Response, user: users.User = Depends(logged_in)) -> None:
    ratelimit.check(f"delete-account:{user.id}", 5, window=3600)
    if not users.verify_user_password(user.id, req.password):
        raise HTTPException(403, "Mật khẩu không đúng")
    if user.is_admin and users.count_admins() <= 1:
        raise HTTPException(409, "Đây là admin cuối cùng, hãy cấp quyền admin cho người khác trước khi xoá.")
    chat.delete_user_data(user.id, req.delete_messages)
    lists.delete_user_data(user.id)
    library.delete_user_data(user.id)
    social.delete_user_data(user.id)
    delete_user_events(user.id)
    users.delete_user(user.id)
    response.delete_cookie(COOKIE, path="/")
    log.info("Đã xoá tài khoản id=%s theo yêu cầu của chủ tài khoản", user.id)
