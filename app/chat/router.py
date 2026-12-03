import asyncio
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field

from ..accounts import users
from ..accounts.deps import logged_in, require_verified
from ..assistant import chat_bot
from ..core import ratelimit, spa
from . import links, realtime, service
from .service import ChatError

log = logging.getLogger("uvicorn.error")
router = APIRouter()

HEARTBEAT_SECONDS = 20


def _call(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except ChatError as e:
        raise HTTPException(e.status, e.message) from e


def _ip(request: Request) -> str:
    return request.client.host if request.client else "?"


# ---------- cuộc trò chuyện ----------
@router.get("/me/chats")
def conversations(user: users.User = Depends(logged_in)) -> list[dict]:
    return service.list_conversations(user.id)


@router.get("/me/chats/summary")
def chat_summary(user: users.User = Depends(logged_in)) -> dict:
    return {"unread": service.unread_total(user.id)}


class DirectBody(BaseModel):
    friend_id: int


@router.post("/me/chats/direct")
def open_direct(req: DirectBody, user: users.User = Depends(logged_in)) -> dict:
    require_verified(user, "nhắn tin")
    return _call(service.open_direct, user.id, req.friend_id)


class GroupBody(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    member_ids: list[int] = Field(default_factory=list, max_length=29)


@router.post("/me/chats/groups", status_code=201)
def create_group(req: GroupBody, user: users.User = Depends(logged_in)) -> dict:
    require_verified(user, "tạo nhóm")
    ratelimit.check(f"chat-group:{user.id}", 10, window=3600)
    return _call(service.create_group, user.id, req.name, req.member_ids)


class JoinBody(BaseModel):
    code: str = Field(max_length=64)


@router.post("/me/chats/join")
def join(req: JoinBody, user: users.User = Depends(logged_in)) -> dict:
    require_verified(user, "tham gia nhóm")
    ratelimit.check(f"chat-join:{user.id}", 20, window=3600)
    return _call(service.join_by_token, user.id, req.code)


@router.get("/me/chats/{conv_id}")
def get_conversation(conv_id: int, user: users.User = Depends(logged_in)) -> dict:
    return _call(service.get_conversation, user.id, conv_id)


class RenameBody(BaseModel):
    name: str = Field(min_length=1, max_length=60)


@router.patch("/me/chats/{conv_id}")
def rename(conv_id: int, req: RenameBody, user: users.User = Depends(logged_in)) -> dict:
    return _call(service.rename, user.id, conv_id, req.name)


class MembersBody(BaseModel):
    user_ids: list[int] = Field(min_length=1, max_length=29)


@router.post("/me/chats/{conv_id}/members")
def add_members(conv_id: int, req: MembersBody, user: users.User = Depends(logged_in)) -> dict:
    require_verified(user, "thêm thành viên")
    return _call(service.add_members, user.id, conv_id, req.user_ids)


@router.delete("/me/chats/{conv_id}/members/{member_id}", status_code=204)
def remove_member(conv_id: int, member_id: int, user: users.User = Depends(logged_in)) -> None:
    _call(service.remove_member, user.id, conv_id, member_id)


@router.post("/me/chats/{conv_id}/leave", status_code=204)
def leave(conv_id: int, user: users.User = Depends(logged_in)) -> None:
    _call(service.leave, user.id, conv_id)


class JoinLinkBody(BaseModel):
    enabled: bool | None = None
    regenerate: bool = False


@router.post("/me/chats/{conv_id}/join-link")
def join_link(conv_id: int, req: JoinLinkBody, user: users.User = Depends(logged_in)) -> dict:
    return {"join_token": _call(service.set_join_link, user.id, conv_id, req.enabled, req.regenerate)}


# ---------- tin nhắn ----------
@router.get("/me/chats/{conv_id}/messages")
def messages(conv_id: int, before: int | None = None, after: int | None = None, limit: int = 50,
             user: users.User = Depends(logged_in)) -> dict:
    return _call(service.get_messages, user.id, conv_id, before, after, limit)


class SendBody(BaseModel):
    text: str | None = Field(default=None, max_length=service.MAX_TEXT + 100)
    place_id: int | None = None          # gửi thẻ quán: id quán trong thư viện của mình
    with_rating: bool = False            # kèm sao + nhận xét của mình (ghi chú riêng không bao giờ kèm)


@router.post("/me/chats/{conv_id}/messages", status_code=201)
def send(conv_id: int, req: SendBody, user: users.User = Depends(logged_in)) -> dict:
    require_verified(user, "nhắn tin")
    ratelimit.check(f"chat-send:{user.id}", 20, window=10)
    if (req.text is None) == (req.place_id is None):
        raise HTTPException(400, "Gửi một trong hai: text hoặc place_id.")
    if req.place_id is not None:
        return _call(service.send_place, user.id, conv_id, req.place_id, req.with_rating)
    has_links = req.text is not None and bool(links.find(req.text))
    if has_links:   # mỗi link video có thể tốn tiền AI của người gửi và link Maps gọi dịch vụ ngoài: giữ ở mức vừa phải
        ratelimit.check(f"chat-link:{user.id}", 15, window=600)
    sent = _call(service.send_text, user.id, conv_id, req.text)
    if has_links and links.start(user, conv_id, sent["id"], sent["text"]):
        sent = service.load_message(sent["id"])   # kèm trạng thái "đang lấy quán" của từng link
    if chat_bot.is_mention(sent["text"]):
        chat_bot.handle(user, conv_id, sent["text"])  # câu trả lời tới sau, qua realtime như mọi tin khác
    return sent


# ---------- quán trong cuộc trò chuyện và bình chọn ----------
@router.get("/me/chats/{conv_id}/places")
def chat_places(conv_id: int, user: users.User = Depends(logged_in)) -> list[dict]:
    """Quán đã gửi vào cuộc trò chuyện (mỗi quán một lần), để chọn vào bình chọn."""
    return _call(service.group_places, user.id, conv_id)


@router.delete("/me/chats/{conv_id}/places/{ref}")
def remove_chat_place(conv_id: int, ref: int, user: users.User = Depends(logged_in)) -> dict:
    """Gỡ một quán khỏi danh sách quán của nhóm (mọi thành viên; tin nhắn thẻ quán vẫn còn)."""
    ratelimit.check(f"chat-place-remove:{user.id}", 30, window=60)
    return _call(service.remove_place, user.id, conv_id, ref)


class PollBody(BaseModel):
    question: str = Field(min_length=1, max_length=service.MAX_QUESTION)
    refs: list[int] = Field(min_length=2, max_length=10)          # id tin chứa thẻ quán (GET .../places)
    closes_in_minutes: int | None = Field(default=None, ge=1, le=service.MAX_POLL_MINUTES)
    draft_message_id: int | None = None                            # xác nhận bản nháp của MealMeal AI


class VoteBody(BaseModel):
    option_index: int = Field(ge=0, le=9)


@router.get("/me/chats/{conv_id}/polls")
def polls(conv_id: int, user: users.User = Depends(logged_in)) -> list[dict]:
    return _call(service.list_polls, user.id, conv_id)


@router.post("/me/chats/{conv_id}/polls", status_code=201)
def create_poll(conv_id: int, req: PollBody, user: users.User = Depends(logged_in)) -> dict:
    require_verified(user, "tạo bình chọn")
    ratelimit.check(f"poll-create:{user.id}", 20, window=3600)
    return _call(service.create_poll, user.id, conv_id, req.question, req.refs, req.closes_in_minutes,
                 req.draft_message_id)


@router.put("/me/chats/{conv_id}/polls/{poll_id}/vote")
def vote_poll(conv_id: int, poll_id: int, req: VoteBody, user: users.User = Depends(logged_in)) -> dict:
    require_verified(user, "bình chọn")
    return _call(service.vote_poll, user.id, conv_id, poll_id, req.option_index)


@router.post("/me/chats/{conv_id}/polls/{poll_id}/close")
def close_poll(conv_id: int, poll_id: int, user: users.User = Depends(logged_in)) -> dict:
    return _call(service.close_poll, user.id, conv_id, poll_id)


@router.post("/me/chats/{conv_id}/polls/{poll_id}/revote", status_code=201)
def revote_poll(conv_id: int, poll_id: int, user: users.User = Depends(logged_in)) -> dict:
    """Hoà: tạo bình chọn mới chỉ giữa các quán hoà."""
    require_verified(user, "tạo bình chọn")
    ratelimit.check(f"poll-create:{user.id}", 20, window=3600)
    return _call(service.revote_poll, user.id, conv_id, poll_id)


@router.delete("/me/chats/{conv_id}/messages/{msg_id}", status_code=204)
def delete_message(conv_id: int, msg_id: int, user: users.User = Depends(logged_in)) -> None:
    _call(service.delete_message, user.id, conv_id, msg_id)


@router.post("/me/chats/{conv_id}/messages/{msg_id}/save")
def save_card(conv_id: int, msg_id: int, user: users.User = Depends(logged_in)) -> dict:
    ratelimit.check(f"chat-save:{user.id}", 30)
    return {"outcome": _call(service.save_card, user.id, conv_id, msg_id)}


class ReportBody(BaseModel):
    reason: str = Field(max_length=20)
    detail: str | None = Field(default=None, max_length=500)


@router.post("/me/chats/{conv_id}/messages/{msg_id}/report", status_code=201)
def report(conv_id: int, msg_id: int, req: ReportBody, user: users.User = Depends(logged_in)) -> dict:
    ratelimit.check(f"chat-report:{user.id}", 10, window=3600)
    return {"id": _call(service.report_message, user.id, conv_id, msg_id, req.reason, req.detail)}


class ReadBody(BaseModel):
    message_id: int


@router.post("/me/chats/{conv_id}/read", status_code=204)
def read(conv_id: int, req: ReadBody, user: users.User = Depends(logged_in)) -> None:
    _call(service.mark_read, user.id, conv_id, req.message_id)


@router.get("/me/chats/{conv_id}/reports")
def owner_reports(conv_id: int, user: users.User = Depends(logged_in)) -> list[dict]:
    return _call(service.owner_reports, user.id, conv_id)


@router.post("/me/chats/{conv_id}/reports/{report_id}/resolve", status_code=204)
def resolve_owner_report(conv_id: int, report_id: int, user: users.User = Depends(logged_in)) -> None:
    if not _call(service.resolve_owner_report, user.id, conv_id, report_id):
        raise HTTPException(404, "không tìm thấy hoặc đã xử lý")


# ---------- link mời vào nhóm ----------
@router.get("/join/{code}")
def join_info(code: str, request: Request) -> dict:
    """Công khai: người chưa đăng nhập cũng thấy mình được mời vào nhóm nào (chỉ tên nhóm và số thành viên)."""
    ratelimit.check(f"join-info:{_ip(request)}", 30)
    info = service.group_by_token(code)
    if not info:
        raise HTTPException(404, "Link mời không hợp lệ hoặc đã bị tắt.")
    return info


@router.get("/g/{code}", include_in_schema=False)
def join_page(code: str, request: Request) -> HTMLResponse:
    ratelimit.check(f"join-info:{_ip(request)}", 30)
    info = service.group_by_token(code)
    if not info:
        return spa.render(f"/g/{code}", "Link không hợp lệ · MealMeal", "Link mời vào nhóm này không còn dùng được.", 404)
    return spa.render(f"/g/{code}", f"Tham gia nhóm “{info['name']}” · MealMeal",
                      f"{info['members']} thành viên đang cùng chọn quán ăn trên MealMeal.")


# ---------- thời gian thực: SSE ----------
def _sse(event: dict) -> str:
    """Một sự kiện SSE. `id:` chỉ có ở tin nhắn (id toàn hệ thống, tăng đơn điệu) để trình duyệt tự gửi Last-Event-ID."""
    head = f"id: {event['id']}\n" if event.get("id") else ""
    return f"{head}event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"


async def event_stream(user_id: int, last_id: int | None, is_disconnected, heartbeat: float = HEARTBEAT_SECONDS):
    """Luồng sự kiện của một user. Đăng ký TRƯỚC khi bù tin đã lỡ để không hở khoảng nào (client loại trùng theo id)."""
    sub = realtime.broker.subscribe(user_id)
    if sub is None:
        yield _sse({"type": "error", "message": "Quá nhiều kết nối"})
        return
    try:
        yield "retry: 3000\n\n"
        if last_id is not None:
            for ev in await asyncio.to_thread(service.messages_after, user_id, last_id):
                yield _sse(ev)
        yield _sse({"type": "ready"})
        while True:
            if await is_disconnected():
                break
            try:
                ev = await asyncio.wait_for(sub.queue.get(), heartbeat)
            except asyncio.TimeoutError:
                if sub.dropped:  # đầy hàng đợi nên đã bỏ sự kiện: bảo client đồng bộ lại
                    sub.dropped = False
                    yield _sse({"type": "resync"})
                else:
                    yield ": ping\n\n"
                continue
            yield _sse(ev)
    finally:
        realtime.broker.unsubscribe(sub)


@router.get("/me/chat/stream")
async def stream(request: Request, after: int | None = None, user: users.User = Depends(logged_in)) -> StreamingResponse:
    """SSE: server đẩy tin xuống, client gửi tin bằng POST thường. Kết nối lại thì trình duyệt tự gửi Last-Event-ID."""
    header = request.headers.get("last-event-id", "")
    last_id = after if after is not None else (int(header) if header.isdigit() else None)
    return StreamingResponse(event_stream(user.id, last_id, request.is_disconnected), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"})
