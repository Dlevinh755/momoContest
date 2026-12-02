"""Xác thực cho route: user đăng nhập (cookie) hoặc script dùng X-API-Key (service)."""
import secrets
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import APIKeyHeader

from ..core import ratelimit
from ..core.config import get_settings
from . import users

COOKIE = "momo_session"


@dataclass
class Caller:
    """Ai đang gọi: user đăng nhập (cookie) hoặc script dùng X-API-Key (service, user=None)."""
    user: users.User | None

    @property
    def is_service(self) -> bool:
        return self.user is None

    @property
    def can_see_all(self) -> bool:
        return self.is_service or self.user.is_admin


_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def caller(request: Request, key: str | None = Security(_key_header)) -> Caller:
    s = get_settings()
    user = users.user_from_session(request.cookies.get(COOKIE))
    if user:
        ratelimit.check(f"user:{user.id}", s.rate_limit_per_min)
        return Caller(user)
    if key and s.api_key and secrets.compare_digest(key, s.api_key):
        ratelimit.check("service", s.rate_limit_per_min)
        return Caller(None)
    raise HTTPException(401, "Chưa đăng nhập")


def logged_in(c: Caller = Depends(caller)) -> users.User:
    if c.user is None:
        raise HTTPException(403, "Cần đăng nhập bằng tài khoản")
    return c.user


def polling_user(request: Request) -> users.User:
    """Đăng nhập cho endpoint hỏi tiến độ: hạn mức riêng, không ăn vào hạn mức thao tác của user."""
    user = users.user_from_session(request.cookies.get(COOKIE))
    if not user:
        raise HTTPException(401, "Chưa đăng nhập")
    ratelimit.check(f"poll:{user.id}", 120)
    return user


def admin_user(user: users.User = Depends(logged_in)) -> users.User:
    if not user.is_admin:
        raise HTTPException(403, "Chỉ admin")
    return user


def require_ai(user: users.User) -> None:
    """Chặn tài khoản tự đăng ký chưa xác minh email khỏi các thao tác tốn tiền AI."""
    if not user.can_use_ai:
        raise HTTPException(403, "Hãy xác minh email trước khi lưu video hoặc tìm quán (kiểm tra hộp thư của bạn).")


def require_verified(user: users.User, action: str) -> None:
    """Chặn tài khoản tự đăng ký chưa xác minh email khỏi những thao tác dễ bị spam (vd: nhắn tin)."""
    if not user.can_use_ai:
        raise HTTPException(403, f"Hãy xác minh email trước khi {action} (kiểm tra hộp thư của bạn).")


def video_limit(user: users.User) -> int:
    """Số video MỚI tối đa mỗi ngày (0 = không giới hạn)."""
    s = get_settings()
    return s.new_user_daily_videos if user.is_new else s.user_daily_videos


def search_limit(user: users.User) -> int:
    s = get_settings()
    return s.new_user_daily_searches if user.is_new else s.user_daily_searches
