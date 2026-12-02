import httpx

from app.places import resolver as places
from app.extraction.schema import Place

RESP = {"places": [
    {"id": "ChIJabc", "displayName": {"text": "Tama Ramen"}, "formattedAddress": "385E3 Nguyễn Trãi, Phường Cầu Ông Lãnh, Hồ Chí Minh",
     "location": {"latitude": 10.76, "longitude": 106.69}, "googleMapsUri": "https://maps.google.com/?cid=1"},
    {"id": "ChIJxyz", "displayName": {"text": "Ramen Bar"}, "formattedAddress": "Quận 3, Hồ Chí Minh",
     "location": {"latitude": 10.78, "longitude": 106.68}},
]}


def test_google_resolve_and_cache(monkeypatch):
    calls = []

    def fake_post(url, json, headers, timeout):
        calls.append((json["textQuery"], headers["X-Goog-FieldMask"]))
        return httpx.Response(200, json=RESP, request=httpx.Request("POST", url))

    monkeypatch.setattr(places.httpx, "post", fake_post)
    r = places.GoogleResolver("k")
    p = Place(name="Tama Ramen", address="385E3 Nguyễn Trãi", city="TP.HCM", confidence=0.9)
    out = places.resolve(p, r)
    assert out.place_id == "google:ChIJabc"
    assert out.maps_url == "https://maps.google.com/?cid=1"
    assert out.match >= 0.75
    # Lần 2 cùng quán: lấy từ cache SQLite, không gọi Google nữa
    places.resolve(p, r)
    assert len(calls) == 1
    assert "places.id" in calls[0][1] and "rating" not in calls[0][1]


def test_google_error_leaves_place_unresolved(monkeypatch):
    def fake_post(url, json, headers, timeout):
        return httpx.Response(403, text="API key not valid", request=httpx.Request("POST", url))

    monkeypatch.setattr(places.httpx, "post", fake_post)
    out = places.resolve(Place(name="Quán X"), places.GoogleResolver("bad"))
    assert out.place_id is None


def test_google_requires_key(monkeypatch):
    import pytest
    from app.core.config import get_settings
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="GOOGLE_MAPS_API_KEY"):
        places.get_resolver("google")
