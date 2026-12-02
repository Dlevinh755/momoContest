"""Chuẩn hoá quán: tìm place_id + toạ độ và tính điểm match.

RESOLVER=google     Google Places API (New) — Text Search (mặc định khi có key)
RESOLVER=nominatim  OpenStreetMap, miễn phí nhưng thiếu nhiều quán VN
RESOLVER=none       tắt
Kết quả tra cứu được cache trong SQLite (bảng geo_cache) để không trả tiền tra lại cùng một quán.
"""
import json
import logging
import re
import threading
import time
from typing import Protocol

import httpx
from rapidfuzz import fuzz
from unidecode import unidecode

from ..core import db
from ..core.config import get_settings
from ..extraction.schema import Place, PlaceCandidate

log = logging.getLogger("uvicorn.error")

NAME_W, ADDR_W = 0.6, 0.4
MAX_CANDIDATES = 3


def norm(s: str | None) -> str:
    return " ".join(unidecode(s or "").lower().replace(",", " ").split())


_DISTRICT_NUM = re.compile(r"\b(?:quan|q|district|d)\s*\.?\s*0*(\d{1,2})\b")


def district_matches(wanted: str, place_text: str) -> bool:
    """'Quận 10' / 'Q10' / 'District 10' / 'Bình Thạnh' so với địa chỉ của quán (bỏ dấu)."""
    w = norm(wanted)
    hay = norm(place_text)
    m = _DISTRICT_NUM.search(w) or re.fullmatch(r"0*(\d{1,2})", w)
    if m:
        return m.group(1) in {x.group(1) for x in _DISTRICT_NUM.finditer(hay)}
    w = re.sub(r"^(quan|huyen|tp|thanh pho|phuong)\s+", "", w)
    return bool(w) and w in hay


def match_score(place: Place, cand_name: str | None, cand_address: str | None) -> float:
    name_sim = fuzz.token_set_ratio(norm(place.name), norm(cand_name)) / 100
    ours = " ".join(filter(None, [place.address, place.district, place.city]))
    if not ours or not cand_address:
        # Không có địa chỉ để đối chiếu: chỉ dựa vào tên
        return round(name_sim, 3)
    addr_sim = fuzz.token_set_ratio(norm(ours), norm(cand_address)) / 100
    return round(NAME_W * name_sim + ADDR_W * addr_sim, 3)


class Candidate(dict):
    """{'place_id', 'name', 'address', 'lat', 'lon', 'maps_url'}"""


class Resolver(Protocol):
    name: str

    def search(self, query: str) -> list[Candidate]: ...


class GoogleResolver:
    """Places API (New) Text Search. Field mask tối thiểu để giữ chi phí thấp."""
    name = "google"
    URL = "https://places.googleapis.com/v1/places:searchText"
    FIELDS = "places.id,places.displayName,places.formattedAddress,places.location,places.googleMapsUri"

    def __init__(self, api_key: str):
        self.api_key = api_key

    def search(self, query: str) -> list[Candidate]:
        r = httpx.post(
            self.URL,
            json={"textQuery": query, "languageCode": "vi", "regionCode": "VN", "pageSize": 5},
            headers={"X-Goog-Api-Key": self.api_key, "X-Goog-FieldMask": self.FIELDS},
            timeout=20,
        )
        if r.status_code >= 400:
            raise httpx.HTTPStatusError(f"Google Places {r.status_code}: {r.text[:300]}", request=r.request, response=r)
        return [
            Candidate(
                place_id=f"google:{x['id']}", name=(x.get("displayName") or {}).get("text", ""),
                address=x.get("formattedAddress"), lat=(x.get("location") or {}).get("latitude"),
                lon=(x.get("location") or {}).get("longitude"), maps_url=x.get("googleMapsUri"),
            )
            for x in r.json().get("places", [])
        ]


class NominatimResolver:
    name = "nominatim"
    URL = "https://nominatim.openstreetmap.org/search"
    _lock = threading.Lock()
    _last = 0.0

    def search(self, query: str) -> list[Candidate]:
        with self._lock:  # Chính sách Nominatim: tối đa 1 request/giây
            wait = 1.05 - (time.monotonic() - NominatimResolver._last)
            if wait > 0:
                time.sleep(wait)
            r = httpx.get(
                self.URL,
                params={"q": query, "format": "jsonv2", "limit": 5, "countrycodes": "vn", "addressdetails": 0},
                headers={"User-Agent": "mealmeal-food-extractor/0.1"},
                timeout=20,
            )
            NominatimResolver._last = time.monotonic()
        r.raise_for_status()
        return [
            Candidate(place_id=f"osm:{x['osm_type']}/{x['osm_id']}", name=x.get("name") or "",
                      address=x.get("display_name"), lat=float(x["lat"]), lon=float(x["lon"]), maps_url=None)
            for x in r.json()
        ]


# ---------- OSM cho quán thêm thủ công (luôn dùng Nominatim, bất kể RESOLVER) ----------
# Chỉ tra khi người dùng bấm xác nhận (không gợi ý khi đang gõ): chính sách Nominatim công cộng cho phép tối đa
# 1 request/giây, không dùng cho tự hoàn thành. Lỗi mạng chỉ làm mất phần địa chỉ/toạ độ tự điền, không làm hỏng việc lưu.
_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
_ADDR_TAIL = re.compile(r",\s*(?:\d{5,6}|Việt Nam|Vietnam)\s*(?=,|$)", re.I)


def _tidy_address(display_name: str | None) -> str | None:
    """Bỏ mã bưu chính và ', Việt Nam' ở cuối địa chỉ OSM cho gọn."""
    if not display_name:
        return None
    s = display_name
    for _ in range(3):
        s = _ADDR_TAIL.sub("", s)
    return s.strip(", ") or None


def reverse_geocode(lat: float, lon: float) -> str | None:
    """Toạ độ → địa chỉ (OSM). None nếu không tra được hoặc lỗi mạng."""
    key = f"osm-reverse|{round(lat, 5)},{round(lon, 5)}"
    hit = geo_cache_get(key)
    if hit is not None:
        return json.loads(hit) or None
    try:
        with NominatimResolver._lock:
            wait = 1.05 - (time.monotonic() - NominatimResolver._last)
            if wait > 0:
                time.sleep(wait)
            r = httpx.get(_REVERSE_URL, params={"lat": lat, "lon": lon, "format": "jsonv2", "zoom": 18,
                                                "accept-language": "vi"},
                          headers={"User-Agent": "mealmeal-food-extractor/0.1"}, timeout=15)
            NominatimResolver._last = time.monotonic()
        r.raise_for_status()
        addr = _tidy_address(r.json().get("display_name"))
    except (httpx.HTTPError, ValueError) as e:
        log.warning("Tra địa chỉ từ toạ độ lỗi (%s, %s): %s", lat, lon, e)
        return None
    geo_cache_put(key, json.dumps(addr or ""))
    return addr


def geocode_address(address: str) -> tuple[float, float] | None:
    """Địa chỉ gõ tay → toạ độ (OSM). None nếu không tra được hoặc lỗi mạng."""
    q = f"{address.strip()}, Việt Nam"
    try:
        cands = _search_cached(NominatimResolver(), q)
    except (httpx.HTTPError, ValueError) as e:
        log.warning("Tra toạ độ từ địa chỉ '%s' lỗi: %s", address, e)
        return None
    return (cands[0]["lat"], cands[0]["lon"]) if cands else None


def get_resolver(name: str) -> Resolver | None:
    """None = tắt chuẩn hoá (RESOLVER=none)."""
    if name in ("", "none", "off"):
        return None
    if name == "google":
        key = get_settings().google_maps_api_key
        if not key:
            raise RuntimeError("RESOLVER=google nhưng chưa đặt GOOGLE_MAPS_API_KEY trong .env")
        return GoogleResolver(key)
    if name == "nominatim":
        return NominatimResolver()
    raise ValueError(f"Resolver chưa hỗ trợ: {name}")


def _search_cached(resolver: Resolver, query: str) -> list[Candidate]:
    key = f"{resolver.name}|{norm(query)}"
    hit = geo_cache_get(key)
    if hit is not None:
        return [Candidate(c) for c in json.loads(hit)]
    cands = resolver.search(query)
    geo_cache_put(key, json.dumps(cands, ensure_ascii=False))
    return cands


def resolve(place: Place, resolver: Resolver) -> Place:
    if not place.name:
        return place
    query = ", ".join(filter(None, [place.name, place.address or place.district, place.city, "Việt Nam"]))
    try:
        cands = _search_cached(resolver, query)
        if not cands and (place.address or place.district):
            cands = _search_cached(resolver, f"{place.name}, {place.city or ''} Việt Nam")
    except httpx.HTTPError as e:
        # Lỗi tra cứu không được làm hỏng job: để quán ở trạng thái chưa chuẩn hoá
        log.warning("Resolver %s lỗi với '%s': %s", resolver.name, place.name, e)
        return place
    scored = sorted(((match_score(place, c["name"], c["address"]), c) for c in cands), key=lambda t: -t[0])
    scored = [(sc, c) for sc, c in scored if sc > 0]
    if not scored:
        return place
    best_score, best = scored[0]
    # Giữ top-3 để người dùng chọn lại chi nhánh khi không chắc (dữ liệu đã có sẵn trong cache, không tốn thêm tiền)
    top = [PlaceCandidate(place_id=c["place_id"], name=c["name"], address=c["address"], lat=c["lat"], lon=c["lon"],
                          maps_url=c.get("maps_url"), score=sc) for sc, c in scored[:MAX_CANDIDATES]]
    return place.model_copy(update={
        "place_id": best["place_id"], "resolved_name": best["name"], "resolved_address": best["address"],
        "lat": best["lat"], "lon": best["lon"], "maps_url": best.get("maps_url"), "match": best_score,
        "candidates": top,
    })


def geo_cache_get(key: str) -> str | None:
    with db.connect() as conn:
        row = conn.execute("SELECT result FROM geo_cache WHERE key=?", (key,)).fetchone()
    return row["result"] if row else None


def geo_cache_put(key: str, result: str) -> None:
    with db._lock, db.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO geo_cache(key,result,created_at) VALUES(?,?,?)", (key, result, db.now()))
