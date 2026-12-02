from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..accounts import users
from ..accounts.deps import logged_in, polling_user
from ..core.events import CLIENT_EVENTS, log_event
from . import library, shared

router = APIRouter()


@router.get("/me/videos")
def my_videos(limit: int = 50, offset: int = 0, user: users.User = Depends(logged_in)) -> list[library.LibraryItem]:
    return library.list_library(user.id, min(max(limit, 1), 200), max(offset, 0))


@router.get("/me/progress")
def progress(user: users.User = Depends(polling_user)) -> list[dict]:
    """Video đang xử lý của user (chỉ trạng thái, rất nhẹ) để giao diện hỏi định kỳ."""
    return library.active_jobs(user.id)


@router.delete("/me/videos/{item_id}", status_code=204)
def remove_video(item_id: int, user: users.User = Depends(logged_in)) -> None:
    job_id = library.remove_from_library(user.id, item_id)
    if job_id is None:
        raise HTTPException(404, "không tìm thấy")
    log_event(user.id, "video_removed", job_id)


class NoteRequest(BaseModel):
    note: str | None = Field(default=None, max_length=500)


@router.patch("/me/videos/{item_id}", status_code=204)
def update_note(item_id: int, req: NoteRequest, user: users.User = Depends(logged_in)) -> None:
    if not library.set_note(user.id, item_id, req.note):
        raise HTTPException(404, "không tìm thấy")
    log_event(user.id, "note_updated", data={"item_id": item_id})


class EventRequest(BaseModel):
    type: str
    job_id: str | None = None
    data: dict | None = None


@router.post("/me/events", status_code=204)
def track(req: EventRequest, user: users.User = Depends(logged_in)) -> None:
    """Hành vi phía giao diện (xem kết quả, mở Maps…) — dữ liệu cho gợi ý cá nhân hoá sau này."""
    if req.type not in CLIENT_EVENTS:
        raise HTTPException(400, f"type phải thuộc {sorted(CLIENT_EVENTS)}")
    if req.job_id and not library.owns_job(user.id, req.job_id):
        raise HTTPException(404, "job not found")
    data = req.data if req.data and len(str(req.data)) <= 2000 else None
    log_event(user.id, req.type, req.job_id, data)


# ---------- quán đã lưu + rating ----------
@router.get("/me/places")
def my_places(user: users.User = Depends(logged_in)) -> list[dict]:
    return shared.list_places(user.id)


class RatingRequest(BaseModel):
    stars: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=300)


@router.put("/me/places/{place_id}/rating", status_code=204)
def rate_place(place_id: int, req: RatingRequest, user: users.User = Depends(logged_in)) -> None:
    if not shared.set_rating(user.id, place_id, req.stars, req.comment):
        raise HTTPException(404, "không tìm thấy")
    log_event(user.id, "place_rated", data={"user_place_id": place_id, "stars": req.stars})


@router.delete("/me/places/{place_id}/rating", status_code=204)
def clear_rating(place_id: int, user: users.User = Depends(logged_in)) -> None:
    if not shared.set_rating(user.id, place_id, None, None):
        raise HTTPException(404, "không tìm thấy")
    log_event(user.id, "place_rating_cleared", data={"user_place_id": place_id})


class VisibilityRequest(BaseModel):
    visibility: str | None = Field(default=None, max_length=10)  # private | friends | null (theo cài đặt chung)


@router.put("/me/places/{place_id}/visibility", status_code=204)
def set_place_visibility(place_id: int, req: VisibilityRequest, user: users.User = Depends(logged_in)) -> None:
    try:
        ok = shared.set_visibility(user.id, place_id, req.visibility)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if not ok:
        raise HTTPException(404, "không tìm thấy")
    log_event(user.id, "place_visibility_set", data={"user_place_id": place_id, "visibility": req.visibility})


@router.delete("/me/places/{place_id}", status_code=204)
def unsave_place(place_id: int, user: users.User = Depends(logged_in)) -> None:
    if not shared.remove_place(user.id, place_id):
        raise HTTPException(404, "không tìm thấy")
    log_event(user.id, "place_removed", data={"user_place_id": place_id})
