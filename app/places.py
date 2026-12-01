"""Chuẩn hoá quán: tìm place_id + toạ độ và tính điểm match."""
import threading
import time
from typing import Protocol

import httpx
from rapidfuzz import fuzz
from unidecode import unidecode

from .schema import Place

NAME_W, ADDR_W = 0.6, 0.4


def norm(s: str | None) -> str:
    return " ".join(unidecode(s or "").lower().replace(",", " ").split())


def match_score(place: Place, cand_name: str | None, cand_address: str | None) -> float:
    name_sim = fuzz.token_set_ratio(norm(place.name), norm(cand_name)) / 100
    ours = " ".join(filter(None, [place.address, place.district, place.city]))
    # Không có thông tin địa chỉ để so thì không cộng điểm địa chỉ
    addr_sim = fuzz.token_set_ratio(norm(ours), norm(cand_address)) / 100 if ours and cand_address else 0.0
    return round(NAME_W * name_sim + ADDR_W * addr_sim, 3)


class Candidate(dict):
    """{'place_id', 'name', 'address', 'lat', 'lon'}"""


class Resolver(Protocol):
    def search(self, query: str) -> list[Candidate]: ...


class NominatimResolver:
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
                headers={"User-Agent": "momo-food-extractor/0.1"},
                timeout=20,
            )
            NominatimResolver._last = time.monotonic()
        r.raise_for_status()
        return [
            Candidate(place_id=f"osm:{x['osm_type']}/{x['osm_id']}", name=x.get("name") or "",
                      address=x.get("display_name"), lat=float(x["lat"]), lon=float(x["lon"]))
            for x in r.json()
        ]


_cache: dict[tuple[str, str], list[Candidate]] = {}


def get_resolver(name: str) -> Resolver | None:
    """None = tắt chuẩn hoá (RESOLVER=none)."""
    if name in ("", "none", "off"):
        return None
    if name == "nominatim":
        return NominatimResolver()
    raise ValueError(f"Resolver chưa hỗ trợ: {name}")


def resolve(place: Place, resolver: Resolver) -> Place:
    if not place.name:
        return place
    key = (norm(place.name), norm(place.district))
    if key not in _cache:
        query = ", ".join(filter(None, [place.name, place.address or place.district, place.city, "Việt Nam"]))
        try:
            cands = resolver.search(query)
            if not cands and (place.address or place.district):
                cands = resolver.search(f"{place.name}, {place.city or ''} Việt Nam")
        except httpx.HTTPError:
            cands = []
        _cache[key] = cands
    best, best_score = None, 0.0
    for c in _cache[key]:
        sc = match_score(place, c["name"], c["address"])
        if sc > best_score:
            best, best_score = c, sc
    if best is None:
        return place
    return place.model_copy(update={
        "place_id": best["place_id"], "resolved_name": best["name"], "resolved_address": best["address"],
        "lat": best["lat"], "lon": best["lon"], "match": best_score,
    })
