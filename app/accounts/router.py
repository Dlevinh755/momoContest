from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..core import ratelimit
from ..core.events import log_event
from . import users
from .deps import COOKIE, logged_in

router = APIRouter()


class LoginRequest(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


@router.post("/auth/login")
def login(req: LoginRequest, request: Request, response: Response) -> users.User:
    ip = request.client.host if request.client else "?"
    ratelimit.check(f"login:{ip}", 10)  # chống dò mật khẩu
    user = users.authenticate(req.username, req.password)
    if not user:
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
    token = users.create_session(user, request.headers.get("user-agent"))
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(COOKIE, token, max_age=users.SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=secure, path="/")
    log_event(user.id, "login")
    return user


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    users.delete_session(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")


@router.get("/auth/me")
def me(user: users.User = Depends(logged_in)) -> users.User:
    return user
