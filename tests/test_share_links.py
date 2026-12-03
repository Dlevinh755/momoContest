"""Link bọc của Facebook (l.facebook.com/l.php?u=...) và link Google chia sẻ share.google."""
import httpx
import pytest

from app.accounts import users
from app.core import urls
from app.places import maps_add, maps_link, resolver
from app.places.maps_link import MapsLinkError

SHARE = "https://share.google/uhKSrnxk5bZ7UW1HJ"
WRAPPED = ("https://l.facebook.com/l.php?u=https%3A%2F%2Fshare.google%2FuhKSrnxk5bZ7UW1HJ%3Ffbclid%3DIwZXh0bgNhZW0"
           "&h=AUDoget6Q5Wcywk5w1UP3HFSus2w0GBige2D")
HOP = "https://www.google.com/share.google?q=uhKSrnxk5bZ7UW1HJ"
PLACE = ("https://www.google.com/search?client=ms-android-oppo-rvo2&kgmid=/g/11y91m32d_&q=Dooing+Coffee+Lab"
         "&source=sh/x/loc/uni/m1/2")


def test_unwrap_facebook_redirect():
    assert urls.unwrap(WRAPPED) == SHARE + "?fbclid=IwZXh0bgNhZW0"
    assert urls.unwrap("https://lm.facebook.com/l.php?u=https%3A%2F%2Fyoutu.be%2Fabc") == "https://youtu.be/abc"
    assert urls.unwrap("https://www.facebook.com/l.php?u=https%3A%2F%2Fyoutu.be%2Fabc") == "https://youtu.be/abc"
    assert urls.unwrap("https://youtu.be/abc") == "https://youtu.be/abc"
    assert urls.unwrap("https://l.facebook.com/l.php?u=javascript%3Aalert(1)") == "https://l.facebook.com/l.php?u=javascript%3Aalert(1)"
    assert urls.unwrap("https://l.facebook.com/l.php") == "https://l.facebook.com/l.php"


def test_wrapped_link_is_not_a_facebook_video():
    assert urls.platform_of(WRAPPED) is None                      # trước đây bị coi là video Facebook
    assert urls.platform_of("https://l.facebook.com/l.php?u=https%3A%2F%2Fyoutu.be%2Fabc") == "youtube"
    assert urls.platform_of("https://l.facebook.com/l.php?u=https%3A%2F%2Fvt.tiktok.com%2FZS1%2F") == "tiktok"
    assert urls.url_hash("https://l.facebook.com/l.php?u=https%3A%2F%2Fyoutu.be%2Fabc") == urls.url_hash("https://youtu.be/abc")


def test_find_links_unwraps_and_share_host_is_a_link():
    assert urls.find_links(f"xem nè {WRAPPED}") == [SHARE + "?fbclid=IwZXh0bgNhZW0"]
    assert urls.has_link("share.google/abc123")                   # câu hỏi chứa link không gửi cho AI tìm kiếm


def test_is_maps_link_share_google():
    assert maps_link.is_maps_link(SHARE) and maps_link.is_maps_link("share.google/abc") and maps_link.is_maps_link(WRAPPED)
    assert maps_link.is_maps_link(HOP)
    assert not maps_link.is_maps_link("https://share.google/")
    assert not maps_link.is_maps_link("https://share.google.evil.com/abc")
    assert not maps_link.is_maps_link("https://www.google.com/share.google.evil")
    assert maps_link.normalize(WRAPPED) == SHARE                  # bỏ fbclid để dán lại không thành bản trùng


def _fake_get(chain):
    seen = []

    def get(url, **kw):
        seen.append(url)
        assert kw.get("follow_redirects") is False
        status, loc = chain[url]
        return httpx.Response(status, headers={"location": loc} if loc else {}, request=httpx.Request("GET", url))
    return get, seen


def test_share_google_resolves_to_place_name(monkeypatch):
    get, seen = _fake_get({SHARE: (302, HOP), HOP: (301, PLACE)})
    monkeypatch.setattr(maps_link.httpx, "get", get)
    assert maps_link.resolve(WRAPPED) == {"name": "Dooing Coffee Lab", "lat": None, "lon": None}
    assert seen == [SHARE, HOP]                                   # không gọi trang kết quả, không gọi host ngoài Google


def test_share_google_search_without_place_is_refused(monkeypatch):
    plain = "https://www.google.com/search?q=quan+an+ngon"
    get, seen = _fake_get({SHARE: (302, HOP), HOP: (301, plain)})
    monkeypatch.setattr(maps_link.httpx, "get", get)
    with pytest.raises(MapsLinkError):
        maps_link.resolve(SHARE)
    get, _ = _fake_get({SHARE: (302, "https://evil.com/x")})
    monkeypatch.setattr(maps_link.httpx, "get", get)
    with pytest.raises(MapsLinkError):
        maps_link.resolve(SHARE)


def test_share_google_name_only_unknown_to_osm_gives_clear_error(monkeypatch):
    u = users.create_user("anh", "matkhau-an-123")
    get, _ = _fake_get({SHARE: (302, HOP), HOP: (301, PLACE)})
    monkeypatch.setattr(maps_link.httpx, "get", get)
    monkeypatch.setattr(resolver, "geocode_address", lambda q: None)
    with pytest.raises(maps_add.MapsAddError) as e:
        maps_add.add_from_link(u.id, WRAPPED)
    assert e.value.status == 400 and "Dooing Coffee Lab" in e.value.message


def test_share_google_name_found_in_osm_saves_place(monkeypatch):
    u = users.create_user("anh", "matkhau-an-123")
    get, _ = _fake_get({SHARE: (302, HOP), HOP: (301, PLACE)})
    monkeypatch.setattr(maps_link.httpx, "get", get)
    monkeypatch.setattr(resolver, "geocode_address", lambda q: (10.7601, 106.7002))
    monkeypatch.setattr(resolver, "reverse_geocode", lambda lat, lon: "1 Test, Quận 1")
    upid, existed = maps_add.add_from_link(u.id, WRAPPED)
    assert not existed
    assert maps_add.add_from_link(u.id, SHARE + "?fbclid=khac") == (upid, True)   # fbclid khác vẫn là cùng một quán


def test_api_name_only_error_carries_place_name(monkeypatch):
    from fastapi.testclient import TestClient

    from app import api
    from app.core import ratelimit
    users.create_user("anh", "matkhau-an-123")
    get, _ = _fake_get({SHARE: (302, HOP), HOP: (301, PLACE)})
    monkeypatch.setattr(maps_link.httpx, "get", get)
    monkeypatch.setattr(resolver, "geocode_address", lambda q: None)
    ratelimit._hits.clear()
    with TestClient(api.app) as c:
        assert c.post("/auth/login", json={"username": "anh", "password": "matkhau-an-123"}).status_code == 200
        r = c.post("/me/places/from-maps-link", json={"url": WRAPPED})
        assert r.status_code == 400
        d = r.json()["detail"]
        assert d["place_name"] == "Dooing Coffee Lab" and "Chia sẻ" in d["message"]
        monkeypatch.setattr(resolver, "geocode_address", lambda q: (10.76, 106.7))
        monkeypatch.setattr(resolver, "reverse_geocode", lambda a, b: "1 Test")
        assert c.post("/me/places/from-maps-link", json={"url": WRAPPED}).status_code == 201
