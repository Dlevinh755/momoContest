from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ..accounts import users
from ..accounts.deps import logged_in
from ..core import ratelimit
from . import service
from .service import SocialError

router = APIRouter()


def _ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def _call(fn, *args):
    """Chuyển lỗi nghiệp vụ của social thành HTTP."""
    try:
        return fn(*args)
    except SocialError as e:
        raise HTTPException(e.status, e.message) from e


# ---------- bạn bè ----------
@router.get("/me/friends")
def friends(user: users.User = Depends(logged_in)) -> dict:
    return {"friends": service.list_friends(user.id), **service.list_requests(user.id)}


@router.get("/me/friends/summary")
def friends_summary(user: users.User = Depends(logged_in)) -> dict:
    return service.summary(user.id)


@router.get("/me/friends/search")
def search_user(username: str = Query(min_length=1, max_length=64), user: users.User = Depends(logged_in)) -> dict:
    ratelimit.check(f"friend-search:{user.id}", 30)
    found = service.search(user.id, username)
    if not found:
        raise HTTPException(404, service.NOT_FOUND)
    return found


class RequestBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)


@router.post("/me/friends/requests", status_code=201)
def send_request(req: RequestBody, user: users.User = Depends(logged_in)) -> dict:
    ratelimit.check(f"friend-req:{user.id}", 20)
    return _call(service.send_request, user.id, req.username)


@router.post("/me/friends/requests/{request_id}/accept")
def accept_request(request_id: int, user: users.User = Depends(logged_in)) -> dict:
    return _call(service.accept_request, user.id, request_id)


@router.post("/me/friends/requests/{request_id}/decline", status_code=204)
def decline_request(request_id: int, user: users.User = Depends(logged_in)) -> None:
    _call(service.decline_request, user.id, request_id)


@router.delete("/me/friends/requests/{request_id}", status_code=204)
def cancel_request(request_id: int, user: users.User = Depends(logged_in)) -> None:
    _call(service.cancel_request, user.id, request_id)


@router.delete("/me/friends/{friend_id}", status_code=204)
def remove_friend(friend_id: int, user: users.User = Depends(logged_in)) -> None:
    _call(service.remove_friend, user.id, friend_id)


# ---------- link mời ----------
@router.get("/me/invite")
def my_invite(user: users.User = Depends(logged_in)) -> dict:
    return {"code": service.get_invite(user.id)}


@router.post("/me/invite/regenerate")
def regenerate_invite(user: users.User = Depends(logged_in)) -> dict:
    return {"code": service.regenerate_invite(user.id)}


@router.get("/invite/{code}")
def invite_info(code: str, request: Request) -> dict:
    """Công khai (người chưa đăng nhập cũng xem được ai mời mình): chỉ trả username và tên hiển thị."""
    ratelimit.check(f"invite:{_ip(request)}", 30)
    inviter = service.inviter_of(code)
    if not inviter:
        raise HTTPException(404, "Link mời không hợp lệ hoặc đã bị đổi.")
    return {"username": inviter["username"], "display_name": inviter["display_name"]}


class AcceptInvite(BaseModel):
    code: str = Field(max_length=64)


@router.post("/me/invite/accept")
def accept_invite(req: AcceptInvite, user: users.User = Depends(logged_in)) -> dict:
    ratelimit.check(f"invite-accept:{user.id}", 20)
    return _call(service.accept_invite, user.id, req.code)


# ---------- chặn, báo cáo ----------
@router.get("/me/blocks")
def blocks(user: users.User = Depends(logged_in)) -> list[dict]:
    return service.list_blocks(user.id)


@router.put("/me/blocks/{target_id}", status_code=204)
def block_user(target_id: int, user: users.User = Depends(logged_in)) -> None:
    _call(service.block, user.id, target_id)


@router.delete("/me/blocks/{target_id}", status_code=204)
def unblock_user(target_id: int, user: users.User = Depends(logged_in)) -> None:
    service.unblock(user.id, target_id)


class ReportBody(BaseModel):
    user_id: int
    reason: str = Field(max_length=20)
    detail: str | None = Field(default=None, max_length=500)


@router.post("/me/reports", status_code=201)
def report(req: ReportBody, user: users.User = Depends(logged_in)) -> dict:
    ratelimit.check(f"report:{user.id}", 10, window=3600)
    return {"id": _call(service.report_user, user.id, req.user_id, req.reason, req.detail)}


# ---------- quyền riêng tư ----------
class PrivacyBody(BaseModel):
    default_visibility: str = Field(max_length=10)


@router.get("/me/privacy")
def get_privacy(user: users.User = Depends(logged_in)) -> dict:
    return {"default_visibility": service.get_default_visibility(user.id)}


@router.put("/me/privacy")
def set_privacy(req: PrivacyBody, user: users.User = Depends(logged_in)) -> dict:
    _call(service.set_default_visibility, user.id, req.default_visibility)
    return {"default_visibility": req.default_visibility}
