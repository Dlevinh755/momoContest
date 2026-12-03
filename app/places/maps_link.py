"""Đọc tên và toạ độ của MỘT quán từ link Google Maps (không dùng API, không tốn tiền).

Nhận: link đầy đủ (google.com/maps/place/..., maps.google.com/...) và link rút gọn (maps.app.goo.gl/..., goo.gl/maps/...).
KHÔNG nhận link danh sách đã lưu / bản đồ tuỳ chỉnh (Google không có API công khai cho chúng).

An toàn (chống SSRF): chỉ gửi request tới các host Google trong danh sách cho phép; mỗi lần chuyển hướng đều kiểm
lại host; tối đa vài lần chuyển hướng, thời gian chờ ngắn, không tải nội dung trang (chỉ đọc địa chỉ đích).
"""
import re
from urllib.parse import parse_qs, unquote_plus, urljoin, urlsplit

import httpx

from ..core import urls

MAX_REDIRECTS = 5
TIMEOUT = 8

_SHORT_HOSTS = {"maps.app.goo.gl", "goo.gl", "share.google"}
_FULL_HOSTS = {"maps.google.com", "google.com", "www.google.com", "google.com.vn", "www.google.com.vn"}
_CONSENT_HOSTS = {"consent.google.com"}      # trang xin đồng ý cookie: địa chỉ đích nằm trong tham số `continue`
_LISTS = re.compile(r"/maps/(?:placelists|@|d/|contrib)|/maps/d\b", re.I)


class MapsLinkError(ValueError):
    """Message hiển thị được cho người dùng."""


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def normalize(url: str) -> str:
    """Link người dùng dán → link dùng để lưu và tra: bóc link bọc của Facebook; link share.google bỏ phần query
    (fbclid… làm cùng một quán thành nhiều link khác nhau, mã quán nằm trong đường dẫn)."""
    u = urls.unwrap(url)
    if host_of(u if re.match(r"^https?://", u, re.I) else "https://" + u) == "share.google":
        u = u.split("?", 1)[0].split("#", 1)[0]
    return u


def _is_share_hop(host: str, path: str) -> bool:
    """Bước giữa của link share.google: https://www.google.com/share.google?q=<mã>."""
    return host in _FULL_HOSTS and path.lower() == "/share.google"


def _is_place_search(url: str) -> bool:
    """Trang kết quả đích của link share.google khi nó là MỘT địa điểm: /search?q=<tên>&kgmid=<mã knowledge graph>."""
    u = urlsplit(url)
    host, q = (u.hostname or "").lower(), parse_qs(u.query)
    return host in _FULL_HOSTS and u.path.lower() == "/search" and bool(q.get("kgmid")) and bool(q.get("q"))


def is_maps_link(url: str) -> bool:
    """Có phải link Google Maps (đầy đủ hoặc rút gọn)? Chỉ xét tên miền và đường dẫn, không gọi mạng."""
    url = urls.unwrap(url)
    try:
        u = urlsplit(url.strip() if re.match(r"^https?://", url.strip(), re.I) else "https://" + url.strip())
    except ValueError:
        return False
    host, path = (u.hostname or "").lower(), u.path or "/"
    if host in ("maps.app.goo.gl", "share.google"):
        return path != "/"
    if _is_share_hop(host, path):
        return True
    if host == "goo.gl":
        return path.lower().startswith("/maps")
    if host == "maps.google.com":
        return True
    return host in _FULL_HOSTS and path.lower().startswith("/maps")


def _allowed(url: str) -> bool:
    return is_maps_link(url) or host_of(url) in _CONSENT_HOSTS or _is_place_search(url)


def _coords_from_data(data: str) -> tuple[float, float] | None:
    m = re.search(r"!3d(-?\d+(?:\.\d+)?)!4d(-?\d+(?:\.\d+)?)", data)   # ghim chính xác của quán
    return (float(m.group(1)), float(m.group(2))) if m else None


def _valid(lat: float, lon: float) -> bool:
    return -90 <= lat <= 90 and -180 <= lon <= 180


def parse(final_url: str) -> dict:
    """Địa chỉ đích đã đầy đủ → {name, lat, lon}. MapsLinkError nếu không đọc được vị trí."""
    u = urlsplit(final_url)
    path, query = unquote_plus(u.path), parse_qs(u.query)
    if path.lower() == "/search":      # đích của link share.google: chỉ có tên quán (q), không có toạ độ
        if not _is_place_search(final_url):
            raise MapsLinkError("Đây là kết quả tìm kiếm, không phải link của một quán.")
        return {"name": query["q"][0].strip() or None, "lat": None, "lon": None}
    if _LISTS.search(path) or "/maps/placelists" in path:
        raise MapsLinkError("Đây là link danh sách hoặc bản đồ, MealMeal chỉ nhận link của một quán.")
    name = None
    m = re.search(r"/maps/place/([^/@]+)", path)
    if m:
        name = m.group(1).replace("+", " ").strip() or None
    elif re.search(r"/maps/search/([^/@]+)", path):
        name = re.search(r"/maps/search/([^/@]+)", path).group(1).strip() or None
    coords = _coords_from_data(unquote_plus(u.path) + "?" + unquote_plus(u.query))
    if not coords:
        m = re.search(r"@(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)", path)
        if m:
            coords = (float(m.group(1)), float(m.group(2)))
    if not coords:
        for k in ("q", "query", "ll", "center"):
            v = (query.get(k) or [""])[0]
            m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", v)
            if m:
                coords = (float(m.group(1)), float(m.group(2)))
                break
            if v and not name and not re.fullmatch(r"[\d.,\s-]+", v):
                name = v.strip()
    if name and re.fullmatch(r"[\d.,\s+-]+", name):      # tên chỉ là toạ độ ("10.76,106.69")
        m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", name)
        if m and not coords:
            coords = (float(m.group(1)), float(m.group(2)))
        name = None
    if coords and not _valid(*coords):
        coords = None
    if not coords and not name:
        raise MapsLinkError("Không đọc được vị trí từ link này. Hãy mở quán trong Google Maps rồi chia sẻ lại link của quán.")
    return {"name": name, "lat": coords[0] if coords else None, "lon": coords[1] if coords else None}


def resolve(url: str) -> dict:
    """Link Google Maps (có thể rút gọn) → {name, lat, lon}. Chỉ đi theo host Google đã cho phép."""
    url = normalize(url)
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    if not is_maps_link(url):
        raise MapsLinkError("Đây không phải link Google Maps của một quán.")
    cur = url
    for _ in range(MAX_REDIRECTS + 1):
        if host_of(cur) in _CONSENT_HOSTS:
            nxt = (parse_qs(urlsplit(cur).query).get("continue") or [""])[0]
            if not nxt or not is_maps_link(nxt):
                raise MapsLinkError("Không mở được link này. Hãy thử lại sau.")
            cur = nxt
            continue
        if host_of(cur) not in _SHORT_HOSTS and not _is_share_hop(host_of(cur), urlsplit(cur).path):
            return parse(cur)                    # link đầy đủ: đọc ngay từ địa chỉ, không cần gọi mạng
        try:
            r = httpx.get(cur, follow_redirects=False, timeout=TIMEOUT, headers={"User-Agent": "Mozilla/5.0"})
        except httpx.HTTPError as e:
            raise MapsLinkError("Không mở được link này. Hãy thử lại sau.") from e
        loc = r.headers.get("location")
        if r.status_code not in (301, 302, 303, 307, 308) or not loc:
            raise MapsLinkError("Không đọc được vị trí từ link này.")
        cur = urljoin(cur, loc)
        if not _allowed(cur):
            raise MapsLinkError("Link này không dẫn tới Google Maps.")
    raise MapsLinkError("Link này chuyển hướng quá nhiều lần.")
