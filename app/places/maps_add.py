"""Lưu MỘT quán từ link Google Maps (dùng chung cho `POST /me/places/from-maps-link` và link dán vào chat).

Không tốn AI; chỉ theo redirect giữa các host Google (`maps_link`) và tra địa chỉ OSM (Nominatim, có cache). Dán lại cùng
link thì trả quán đã có, không tạo bản trùng và không tính vào hạn mức.
"""
from ..core.events import count_today, log_event
from . import maps_link, resolver, shared

MAX_MANUAL_PER_DAY = 50   # tra địa chỉ dùng Nominatim công cộng (chung cho cả app): giữ mỗi người ở mức vừa phải


class MapsAddError(Exception):
    def __init__(self, status: int, message: str, place_name: str | None = None):
        super().__init__(message)
        self.status, self.message = status, message
        self.place_name = place_name   # link chỉ cho biết tên quán: giao diện dùng để dựng nút "Mở trong Google Maps"


def check_manual_quota(user_id: int) -> None:
    if count_today(user_id, "place_manual_added") >= MAX_MANUAL_PER_DAY:
        raise MapsAddError(429, f"Bạn đã thêm {MAX_MANUAL_PER_DAY} quán hôm nay, thử lại ngày mai.")


def add_from_link(user_id: int, url: str) -> tuple[int, bool]:
    """→ (id user_places, đã_có_từ_trước)."""
    source = maps_link.normalize(url)
    existing = shared.find_manual_by_source(user_id, source)
    if existing:
        return existing, True
    check_manual_quota(user_id)
    try:
        info = maps_link.resolve(source)
    except maps_link.MapsLinkError as e:
        raise MapsAddError(400, str(e)) from e
    lat, lon, address, geo_source = info["lat"], info["lon"], None, None
    if lat is None and info["name"]:   # link chỉ có tên quán: thử tìm toạ độ bằng OSM (ước lượng)
        pos = resolver.geocode_address(info["name"])
        if pos and shared.in_vietnam(*pos):
            lat, lon, geo_source = pos[0], pos[1], "osm"
    if lat is not None:
        address = resolver.reverse_geocode(lat, lon)
    try:
        upid = shared.create_manual(user_id, name=info["name"], address=address, lat=lat, lon=lon, origin="maps_link",
                                    source_url=source, address_source="osm", geo_source=geo_source)
    except ValueError as e:
        if info["name"]:   # vd. link share.google chỉ cho tên quán mà OSM không có
            raise MapsAddError(400, f"Link này chỉ cho biết tên quán “{info['name']}”, chưa tìm được vị trí. "
                                    "Hãy mở quán trong Google Maps, bấm Chia sẻ rồi dán link maps.app.goo.gl.",
                               place_name=info["name"]) from e
        raise MapsAddError(400, "Không xác định được vị trí quán từ link này.") from e
    log_event(user_id, "place_manual_added", data={"via": "maps_link", "has_address": bool(address), "has_pos": lat is not None})
    return upid, False
