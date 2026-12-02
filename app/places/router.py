from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ..accounts import users
from ..accounts.deps import logged_in, polling_user
from ..core.events import CLIENT_EVENTS, count_today, log_event
from . import discover, library, maps_link, resolver, shared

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


class CorrectionRequest(BaseModel):
    candidate_index: int | None = Field(default=None, ge=0, le=9)   # chọn một chi nhánh trong gợi ý (place.candidates)
    name: str | None = Field(default=None, max_length=120)          # hoặc sửa tay
    address: str | None = Field(default=None, max_length=250)
    note: str | None = Field(default=None, max_length=500)          # chỉ quán thêm thủ công (ghi chú riêng)


def _entry(user_id: int, place_id: int) -> dict:
    entries = shared.list_places(user_id, [place_id])
    if not entries:
        raise HTTPException(404, "không tìm thấy")
    return entries[0]


# ---------- quán không có video: thêm tại chỗ / từ link Google Maps ----------
MAX_MANUAL_PER_DAY = 50   # tra địa chỉ dùng Nominatim công cộng (chung cho cả app): giữ mỗi người ở mức vừa phải


class ManualPlaceRequest(BaseModel):
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    name: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=250)
    note: str | None = Field(default=None, max_length=500)


def _check_manual_quota(user_id: int) -> None:
    if count_today(user_id, "place_manual_added") >= MAX_MANUAL_PER_DAY:
        raise HTTPException(429, f"Bạn đã thêm {MAX_MANUAL_PER_DAY} quán hôm nay, thử lại ngày mai.")


@router.post("/me/places/manual", status_code=201)
def add_manual_place(req: ManualPlaceRequest, user: users.User = Depends(logged_in)) -> dict:
    """Lưu quán không cần link: vị trí hiện tại (lat/lon) và/hoặc địa chỉ gõ tay; tên và ghi chú để trống được.
    Chỉ có toạ độ thì tra địa chỉ bằng OSM (lỗi mạng thì vẫn lưu); chỉ có địa chỉ thì thử tra toạ độ."""
    _check_manual_quota(user.id)
    if (req.lat is None) != (req.lon is None):
        raise HTTPException(400, "Cần cả vĩ độ và kinh độ.")
    address, source, lat, lon = (req.address or "").strip(), "user", req.lat, req.lon
    via, geo_source = ("gps" if lat is not None else "address"), None
    if lat is not None and not address:
        address, source = resolver.reverse_geocode(lat, lon) or "", "osm"
    elif lat is None and address:
        pos = resolver.geocode_address(address)
        if pos and shared.in_vietnam(*pos):
            lat, lon, geo_source = pos[0], pos[1], "osm"      # ước lượng từ địa chỉ, không phải GPS
    try:
        upid = shared.create_manual(user.id, name=req.name, address=address or None, lat=lat, lon=lon, note=req.note,
                                    origin="manual", address_source=source, geo_source=geo_source)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    log_event(user.id, "place_manual_added", data={"via": via, "has_address": bool(address), "has_pos": lat is not None})
    return _entry(user.id, upid)


MAX_LOCATE_CALLS_PER_DAY = 15   # mỗi lần tra tối đa shared.LOCATE_BATCH quán (Nominatim công cộng dùng chung cả app)


@router.post("/me/places/locate")
def locate_places(user: users.User = Depends(logged_in)) -> dict:
    """Tra toạ độ ước lượng (OSM) cho một nhóm quán có địa chỉ nhưng chưa có toạ độ, để vẽ trên bản đồ.
    Trả {located, missed, remaining}; giao diện gọi lại cho đến khi remaining = 0."""
    if count_today(user.id, "places_located") >= MAX_LOCATE_CALLS_PER_DAY:
        raise HTTPException(429, "Hôm nay bạn đã tra vị trí nhiều lần, thử lại ngày mai.")
    res = shared.locate_missing(user.id)
    if res["located"] + res["missed"]:   # lần không có gì để tra không tính vào hạn mức
        log_event(user.id, "places_located", data=res)
    return res


class MapsLinkRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2000)


@router.post("/me/places/from-maps-link", status_code=201)
def add_place_from_maps_link(req: MapsLinkRequest, user: users.User = Depends(logged_in)) -> dict:
    """Lưu MỘT quán từ link Google Maps (đầy đủ hoặc rút gọn). Dán lại cùng link thì trả quán đã có."""
    source = req.url.strip()
    existing = shared.find_manual_by_source(user.id, source)
    if existing:
        return _entry(user.id, existing)
    _check_manual_quota(user.id)
    try:
        info = maps_link.resolve(source)
    except maps_link.MapsLinkError as e:
        raise HTTPException(400, str(e)) from e
    lat, lon, address, geo_source = info["lat"], info["lon"], None, None
    if lat is None and info["name"]:   # link chỉ có tên quán: thử tìm toạ độ bằng OSM (ước lượng)
        pos = resolver.geocode_address(info["name"])
        if pos and shared.in_vietnam(*pos):
            lat, lon, geo_source = pos[0], pos[1], "osm"
    if lat is not None:
        address = resolver.reverse_geocode(lat, lon)
    try:
        upid = shared.create_manual(user.id, name=info["name"], address=address, lat=lat, lon=lon, origin="maps_link",
                                    source_url=source, address_source="osm", geo_source=geo_source)
    except ValueError as e:
        raise HTTPException(400, "Không xác định được vị trí quán từ link này.") from e
    log_event(user.id, "place_manual_added", data={"via": "maps_link", "has_address": bool(address), "has_pos": lat is not None})
    return _entry(user.id, upid)


@router.patch("/me/places/{place_id}")
def correct_place(place_id: int, req: CorrectionRequest, user: users.User = Depends(logged_in)) -> dict:
    """Chọn lại chi nhánh hoặc sửa tên/địa chỉ quán (chỉ trong thư viện của bạn); quán thành 'bạn đã xác nhận'."""
    try:
        ok = shared.correct_place(user.id, place_id, req.candidate_index, req.name, req.address, req.note)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if not ok:
        raise HTTPException(404, "không tìm thấy")
    log_event(user.id, "place_corrected", data={"user_place_id": place_id,
                                                "via": "candidate" if req.candidate_index is not None else "manual"})
    return _entry(user.id, place_id)


@router.post("/me/places/{place_id}/confirm")
def confirm_place(place_id: int, user: users.User = Depends(logged_in)) -> dict:
    """Giữ nguyên kết quả của AI nhưng đánh dấu bạn đã kiểm tra."""
    if not shared.confirm_place(user.id, place_id):
        raise HTTPException(404, "không tìm thấy")
    log_event(user.id, "place_confirmed", data={"user_place_id": place_id})
    return _entry(user.id, place_id)


@router.delete("/me/places/{place_id}/correction")
def clear_place_correction(place_id: int, user: users.User = Depends(logged_in)) -> dict:
    """Bỏ lựa chọn của bạn, quay về dữ liệu AI trích xuất."""
    if not shared.clear_correction(user.id, place_id):
        raise HTTPException(404, "không tìm thấy")
    log_event(user.id, "place_correction_cleared", data={"user_place_id": place_id})
    return _entry(user.id, place_id)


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


# ---------- khám phá quán bạn bè ----------
@router.get("/me/discover")
def discover_places(city: str | None = Query(default=None, max_length=80), district: str | None = Query(default=None, max_length=80),
                    limit: int = Query(default=30, ge=1, le=discover.MAX_LIMIT), user: users.User = Depends(logged_in)) -> dict:
    """Quán bạn bè đang chia sẻ (chưa có trong thư viện của mình), lọc theo khu vực nhập tay, kèm lý do gợi ý."""
    return discover.discover(user.id, (city or "").strip() or None, (district or "").strip() or None, limit)


class DiscoverSave(BaseModel):
    shared_place_id: int


@router.post("/me/discover/save")
def discover_save(req: DiscoverSave, user: users.User = Depends(logged_in)) -> dict:
    outcome = discover.save(user.id, req.shared_place_id)
    if not outcome:
        raise HTTPException(404, "Quán này không còn được bạn bè chia sẻ.")
    log_event(user.id, "discover_saved", data={"shared_place_id": req.shared_place_id, "outcome": outcome})
    return {"outcome": outcome}
