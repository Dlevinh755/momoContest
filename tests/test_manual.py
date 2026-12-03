"""P3: quán không có video: thêm tại chỗ (GPS / địa chỉ), link Google Maps, tìm kiếm, chia sẻ, xoá tài khoản."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app import api
from app.accounts import users
from app.assistant import search
from app.core import db, ratelimit
from app.places import maps_link, resolver, shared
from app.places.maps_link import MapsLinkError


@pytest.fixture
def two():
    return users.create_user("anh", "matkhau-an-123"), users.create_user("binh", "matkhau-binh-123")


@pytest.fixture(autouse=True)
def osm(monkeypatch):
    """Không gọi mạng: địa chỉ/toạ độ giả lập; ghi lại các lần gọi."""
    calls = {"reverse": [], "geocode": []}

    def reverse(lat, lon):
        calls["reverse"].append((lat, lon))
        return "12 Vĩnh Khánh, Phường 8, Quận 4, Thành phố Hồ Chí Minh"

    def geocode(addr):
        calls["geocode"].append(addr)
        return (10.7601, 106.7002)
    monkeypatch.setattr(resolver, "reverse_geocode", reverse)
    monkeypatch.setattr(resolver, "geocode_address", geocode)
    return calls


# ---------- tạo / liệt kê ----------
def test_gps_only_spot_is_saved_with_placeholder_name(two):
    a, _ = two
    upid = shared.create_manual(a.id, lat=10.76, lon=106.69)
    e = shared.list_places(a.id)[0]
    assert e["id"] == upid and e["origin"] == "manual" and e["sources"] == []
    assert e["place"]["name"] == shared.DEFAULT_MANUAL_NAME
    assert (e["place"]["lat"], e["place"]["lon"]) == (10.76, 106.69)
    assert e["confirmation"] == "manual" and e["correction"] is None
    assert e["place"]["confidence"] == 0.0   # không giả làm dữ liệu AI


def test_validation(two):
    a, _ = two
    with pytest.raises(ValueError):
        shared.create_manual(a.id)                                # không có vị trí lẫn địa chỉ
    with pytest.raises(ValueError):
        shared.create_manual(a.id, lat=10.7)                      # thiếu kinh độ
    with pytest.raises(ValueError):
        shared.create_manual(a.id, lat=91, lon=0)
    assert shared.list_places(a.id) == []


def test_address_only_spot_and_note(two):
    a, _ = two
    shared.create_manual(a.id, name="Ốc lề đường", address="534 Vĩnh Khánh, Quận 4", note="  ngon, đi tối  ")
    e = shared.list_places(a.id)[0]
    assert e["place"]["name"] == "Ốc lề đường" and e["place"]["resolved_address"] == "534 Vĩnh Khánh, Quận 4"
    assert e["note"] == "ngon, đi tối" and e["place"]["lat"] is None


def test_two_manual_spots_never_merge(two):
    a, _ = two
    shared.create_manual(a.id, address="1 Vĩnh Khánh, Quận 4")
    shared.create_manual(a.id, address="1 Vĩnh Khánh, Quận 4")
    assert len(shared.list_places(a.id)) == 2


def test_edit_keeps_coordinates_and_fills_shared_address(two):
    a, b = two
    upid = shared.create_manual(a.id, lat=10.76, lon=106.69)
    assert not shared.is_shareable(shared.list_places(a.id)[0])
    assert shared.correct_place(a.id, upid, name="Quán bà Tư", address="9 Khánh Hội, Quận 4", note="chè") is True
    e = shared.list_places(a.id)[0]
    assert e["place"]["name"] == "Quán bà Tư" and e["place"]["resolved_address"] == "9 Khánh Hội, Quận 4"
    assert (e["place"]["lat"], e["place"]["lon"]) == (10.76, 106.69) and e["note"] == "chè"
    assert e["correction"] is None and shared.is_shareable(e)
    with pytest.raises(ValueError):
        shared.correct_place(a.id, upid, candidate_index=0)
    with pytest.raises(ValueError):
        shared.correct_place(a.id, upid)
    assert shared.correct_place(a.id, upid, note="") is True and shared.list_places(a.id)[0]["note"] is None
    assert shared.confirm_place(a.id, upid) is True and shared.list_places(a.id)[0]["confirmed_at"] is None
    assert shared.correct_place(b.id, upid, name="x") is False   # người khác không sửa được


def test_remove_manual_spot(two):
    a, _ = two
    upid = shared.create_manual(a.id, lat=10.76, lon=106.69)
    assert shared.remove_place(a.id, upid) is True
    assert shared.list_places(a.id) == []


# ---------- tìm kiếm ----------
def test_search_finds_manual_spots(monkeypatch, two):
    a, _ = two
    shared.create_manual(a.id, name="Ốc Bà Tư", address="9 Khánh Hội, Quận 4")
    shared.create_manual(a.id, name="Cafe Sáng", address="5 Nguyễn Huệ, Quận 1")
    monkeypatch.setattr(search, "parse_query", lambda q: search.Query(district="Quận 4"))
    res = search.search(a.id, "quán quận 4")
    by_name = {e["place"]["name"]: e["id"] for e in shared.list_places(a.id)}
    first, second = res["results"]                       # ít hơn 3 quán khớp: thêm quán gần giống (đã nới khu vực)
    assert first["user_place_id"] == by_name["Ốc Bà Tư"] and first["relaxed"] == []
    assert second["user_place_id"] == by_name["Cafe Sáng"] and second["relaxed"] == ["khu vực"]
    assert first["job_id"] is None and first["index"] is None and res["total"] == 2


# ---------- chia sẻ ----------
def test_coords_only_spot_is_not_shareable(two):
    a, b = two
    upid = shared.create_manual(a.id, lat=10.76, lon=106.69)
    assert shared.chat_snapshot(a.id, upid, False) is None
    assert shared.save_borrowed(b.id, upid) is None


def test_shared_manual_spot_is_copied_without_note_or_stars(two):
    a, b = two
    upid = shared.create_manual(a.id, name="Ốc Bà Tư", address="9 Khánh Hội, Quận 4", lat=10.76, lon=106.69, note="riêng tư")
    shared.set_rating(a.id, upid, 5, "tuyệt")
    snap = shared.chat_snapshot(a.id, upid, False)
    assert snap and snap["job_id"] is None and snap["manual"]["address"] == "9 Khánh Hội, Quận 4"
    assert "note" not in snap["manual"] and snap["card"]["source"] is None
    assert shared.save_from_snapshot(b.id, snap, a.id) == "saved"
    got = shared.list_places(b.id)[0]
    assert got["origin"] == "copied" and got["place"]["name"] == "Ốc Bà Tư" and got["note"] is None
    assert got["stars"] is None and got["saved_from"]["username"] == "anh"
    assert (got["place"]["lat"], got["place"]["lon"]) == (10.76, 106.69)
    assert got["shared_place_id"] == shared.list_places(a.id)[0]["shared_place_id"]
    assert shared.save_from_snapshot(b.id, snap, a.id) == "already"


def test_save_borrowed_copies_manual_spot(two):
    a, b = two
    upid = shared.create_manual(a.id, name="Chè Thái", address="3 Cô Giang, Quận 1")
    assert shared.save_borrowed(b.id, upid) == "saved"
    assert shared.list_places(b.id)[0]["origin"] == "copied"
    assert shared.save_borrowed(b.id, upid) == "already"


def test_corrupt_snapshot_manual_is_sanitized(two):
    a, b = two
    upid = shared.create_manual(a.id, name="X", address="1 A, Quận 1")
    snap = shared.chat_snapshot(a.id, upid, False)
    snap["manual"] = {"name": ["bad"], "address": "Đúng", "lat": "10", "lon": 500}
    assert shared.save_from_snapshot(b.id, snap, a.id) == "saved"
    p = shared.list_places(b.id)[0]["place"]
    assert p["address"] == "Đúng" and p["lat"] is None and p["name"] == shared.DEFAULT_MANUAL_NAME
    snap["manual"] = "nope"
    assert shared.save_from_snapshot(b.id, snap, a.id) is None


def test_delete_account_removes_manual_rows(two):
    a, b = two
    upid = shared.create_manual(a.id, name="Ốc", address="1 A, Quận 1")
    shared.save_borrowed(b.id, upid)
    shared.delete_user_places(a.id)
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM user_place_manual WHERE user_place_id=?", (upid,)).fetchone()[0] == 0
        assert conn.execute("SELECT from_user_id FROM user_place_manual").fetchone()["from_user_id"] is None
    assert shared.list_places(b.id)[0]["saved_from"] is None


def test_export_includes_manual_spots(two):
    a, _ = two
    shared.create_manual(a.id, name="Ốc", address="1 A, Quận 1")
    row = shared.export_places(a.id)[0]
    assert row["added_via"] == "manual" and "Ốc" in row["manual_data"]


# ---------- link Google Maps ----------
@pytest.mark.parametrize("url,expected", [
    ("https://maps.app.goo.gl/abc123", True),
    ("maps.app.goo.gl/abc123", True),
    ("https://goo.gl/maps/xyz", True),
    ("https://www.google.com/maps/place/Oc+Oanh/@10.76,106.7,17z", True),
    ("https://maps.google.com/?q=10.76,106.7", True),
    ("https://www.google.com/search?q=maps", False),
    ("https://maps.app.goo.gl/", False),
    ("https://evil.com/maps/place/x", False),
    ("https://google.com.evil.com/maps/place/x", False),
    ("https://goo.gl/other", False),
])
def test_is_maps_link(url, expected):
    assert maps_link.is_maps_link(url) is expected


def test_parse_place_url_prefers_exact_pin():
    url = "https://www.google.com/maps/place/%E1%BB%90c+Oanh/@10.7611,106.7022,17z/data=!3m1!4b1!4m6!3m5!1s0x1:0x2!8m2!3d10.7599!4d106.7033"
    assert maps_link.parse(url) == {"name": "Ốc Oanh", "lat": 10.7599, "lon": 106.7033}


def test_parse_variants():
    assert maps_link.parse("https://www.google.com/maps/place/Chè+Thái/@10.77,106.69,15z") == {
        "name": "Chè Thái", "lat": 10.77, "lon": 106.69}
    assert maps_link.parse("https://www.google.com/maps?q=10.77,106.69") == {"name": None, "lat": 10.77, "lon": 106.69}
    assert maps_link.parse("https://www.google.com/maps/search/Ốc+Oanh+Quận+4") == {
        "name": "Ốc Oanh Quận 4", "lat": None, "lon": None}
    assert maps_link.parse("https://www.google.com/maps/place/10.77,106.69") == {"name": None, "lat": 10.77, "lon": 106.69}
    with pytest.raises(MapsLinkError):
        maps_link.parse("https://www.google.com/maps/@10.77,106.69,15z")          # bản đồ, không có quán
    with pytest.raises(MapsLinkError):
        maps_link.parse("https://www.google.com/maps/placelists/list/abc")        # danh sách đã lưu
    with pytest.raises(MapsLinkError):
        maps_link.parse("https://www.google.com/maps")


def _fake_get(chain):
    """chain: {url: (status, location)}; ghi lại các URL đã gọi."""
    seen = []

    def get(url, **kw):
        seen.append(url)
        assert kw.get("follow_redirects") is False
        status, loc = chain[url]
        return httpx.Response(status, headers={"location": loc} if loc else {}, request=httpx.Request("GET", url))
    return get, seen


def test_short_link_follows_redirects_only_to_google(monkeypatch):
    full = "https://www.google.com/maps/place/Oc+Oanh/@10.76,106.70,17z"
    get, seen = _fake_get({"https://maps.app.goo.gl/abc": (302, full)})
    monkeypatch.setattr(maps_link.httpx, "get", get)
    assert maps_link.resolve("maps.app.goo.gl/abc")["name"] == "Oc Oanh"
    assert seen == ["https://maps.app.goo.gl/abc"]                                # link đầy đủ không gọi thêm


def test_short_link_redirecting_elsewhere_is_refused(monkeypatch):
    get, seen = _fake_get({"https://maps.app.goo.gl/abc": (302, "http://169.254.169.254/latest/meta-data")})
    monkeypatch.setattr(maps_link.httpx, "get", get)
    with pytest.raises(MapsLinkError):
        maps_link.resolve("https://maps.app.goo.gl/abc")
    assert seen == ["https://maps.app.goo.gl/abc"]                                # không gọi tới host lạ


def test_consent_page_is_unwrapped(monkeypatch):
    target = "https://www.google.com/maps/place/Oc/@10.7,106.6,17z"
    consent = "https://consent.google.com/ml?continue=" + httpx.URL(target).raw_path.decode()
    consent = "https://consent.google.com/m?continue=https%3A%2F%2Fwww.google.com%2Fmaps%2Fplace%2FOc%2F%4010.7%2C106.6%2C17z"
    get, seen = _fake_get({"https://maps.app.goo.gl/abc": (302, consent)})
    monkeypatch.setattr(maps_link.httpx, "get", get)
    assert maps_link.resolve("https://maps.app.goo.gl/abc")["lat"] == 10.7
    assert seen == ["https://maps.app.goo.gl/abc"]


def test_redirect_loop_and_network_error(monkeypatch):
    loop = {"https://maps.app.goo.gl/a": (302, "https://maps.app.goo.gl/a")}
    get, _ = _fake_get(loop)
    monkeypatch.setattr(maps_link.httpx, "get", get)
    with pytest.raises(MapsLinkError):
        maps_link.resolve("https://maps.app.goo.gl/a")

    def boom(url, **kw):
        raise httpx.ConnectTimeout("timeout")
    monkeypatch.setattr(maps_link.httpx, "get", boom)
    with pytest.raises(MapsLinkError):
        maps_link.resolve("https://maps.app.goo.gl/a")
    with pytest.raises(MapsLinkError):
        maps_link.resolve("https://example.com/maps/place/x")


# ---------- API ----------
def login(c, u, p):
    assert c.post("/auth/login", json={"username": u, "password": p}).status_code == 200


def test_api_add_manual_gps_reverse_geocodes(two, osm):
    ratelimit._hits.clear()
    with TestClient(api.app) as c:
        assert c.post("/me/places/manual", json={"lat": 10.76, "lon": 106.69}).status_code == 401
        login(c, "anh", "matkhau-an-123")
        r = c.post("/me/places/manual", json={"lat": 10.76, "lon": 106.69})
        assert r.status_code == 201
        e = r.json()
        assert e["origin"] == "manual" and e["place"]["resolved_address"].startswith("12 Vĩnh Khánh")
        assert e["place"]["name"] == shared.DEFAULT_MANUAL_NAME
        assert osm["reverse"] == [(10.76, 106.69)]
        assert c.get("/me/places").json()[0]["id"] == e["id"]


def test_api_add_manual_address_only_geocodes(two, osm):
    ratelimit._hits.clear()
    with TestClient(api.app) as c:
        login(c, "anh", "matkhau-an-123")
        e = c.post("/me/places/manual", json={"address": "9 Khánh Hội, Quận 4", "name": "Chè"}).json()
        assert (e["place"]["lat"], e["place"]["lon"]) == (10.7601, 106.7002)
        assert osm["geocode"] == ["9 Khánh Hội, Quận 4"] and osm["reverse"] == []


def test_api_manual_survives_failed_osm(monkeypatch, two):
    ratelimit._hits.clear()
    monkeypatch.setattr(resolver, "reverse_geocode", lambda lat, lon: None)
    monkeypatch.setattr(resolver, "geocode_address", lambda a: None)
    with TestClient(api.app) as c:
        login(c, "anh", "matkhau-an-123")
        e = c.post("/me/places/manual", json={"lat": 10.76, "lon": 106.69}).json()
        assert e["place"]["resolved_address"] is None                   # vẫn lưu được, chỉ có toạ độ
        e2 = c.post("/me/places/manual", json={"address": "Hẻm 5 Khánh Hội"}).json()
        assert e2["place"]["lat"] is None and e2["place"]["resolved_address"] == "Hẻm 5 Khánh Hội"


def test_api_manual_validation_and_quota(monkeypatch, two):
    ratelimit._hits.clear()
    monkeypatch.setattr("app.places.maps_add.MAX_MANUAL_PER_DAY", 2)
    with TestClient(api.app) as c:
        login(c, "anh", "matkhau-an-123")
        assert c.post("/me/places/manual", json={}).status_code == 400
        assert c.post("/me/places/manual", json={"lat": 10.7}).status_code == 400
        assert c.post("/me/places/manual", json={"lat": 123, "lon": 1}).status_code == 422
        for _ in range(2):
            assert c.post("/me/places/manual", json={"lat": 10.76, "lon": 106.69}).status_code == 201
        assert c.post("/me/places/manual", json={"lat": 10.76, "lon": 106.69}).status_code == 429


def test_api_maps_link_creates_once(monkeypatch, two, osm):
    ratelimit._hits.clear()
    full = "https://www.google.com/maps/place/%E1%BB%90c+Oanh/@10.7611,106.7022,17z/data=!3d10.7599!4d106.7033"
    get, seen = _fake_get({"https://maps.app.goo.gl/abc": (302, full)})
    monkeypatch.setattr(maps_link.httpx, "get", get)
    with TestClient(api.app) as c:
        login(c, "anh", "matkhau-an-123")
        r = c.post("/me/places/from-maps-link", json={"url": "https://maps.app.goo.gl/abc"})
        assert r.status_code == 201
        e = r.json()
        assert e["origin"] == "maps_link" and e["place"]["name"] == "Ốc Oanh"
        assert (e["place"]["lat"], e["place"]["lon"]) == (10.7599, 106.7033)
        assert e["place"]["maps_url"] == "https://maps.app.goo.gl/abc" and e["source_url"] == "https://maps.app.goo.gl/abc"
        again = c.post("/me/places/from-maps-link", json={"url": "https://maps.app.goo.gl/abc"}).json()
        assert again["id"] == e["id"] and len(c.get("/me/places").json()) == 1
        assert len(seen) == 1                                          # lần hai không gọi mạng


def test_api_maps_link_errors(monkeypatch, two):
    ratelimit._hits.clear()
    with TestClient(api.app) as c:
        login(c, "anh", "matkhau-an-123")
        for bad in ("https://shopee.vn/x", "https://www.google.com/maps/placelists/list/abc",
                    "https://www.google.com/maps/@10.7,106.6,15z"):
            r = c.post("/me/places/from-maps-link", json={"url": bad})
            assert r.status_code == 400 and r.json()["detail"]
        assert c.get("/me/places").json() == []


def test_api_maps_link_name_only_falls_back_to_osm(monkeypatch, two, osm):
    ratelimit._hits.clear()
    with TestClient(api.app) as c:
        login(c, "anh", "matkhau-an-123")
        e = c.post("/me/places/from-maps-link", json={"url": "https://www.google.com/maps/search/Oc+Oanh+Quan+4"}).json()
        assert e["place"]["name"] == "Oc Oanh Quan 4" and osm["geocode"] == ["Oc Oanh Quan 4"]
        assert e["place"]["lat"] == 10.7601


def test_api_edit_manual_spot_and_events(two):
    ratelimit._hits.clear()
    with TestClient(api.app) as c:
        login(c, "anh", "matkhau-an-123")
        e = c.post("/me/places/manual", json={"lat": 10.76, "lon": 106.69}).json()
        r = c.patch(f"/me/places/{e['id']}", json={"name": "Quán bà Tư", "note": "ngon"})
        assert r.status_code == 200 and r.json()["place"]["name"] == "Quán bà Tư" and r.json()["note"] == "ngon"
        assert c.patch(f"/me/places/{e['id']}", json={"candidate_index": 0}).status_code == 400
        assert c.post(f"/me/places/{e['id']}/confirm").status_code == 200
    with db.connect() as conn:
        types = [r["type"] for r in conn.execute("SELECT type FROM user_events WHERE type='place_manual_added'")]
    assert types == ["place_manual_added"]


def test_search_rejects_maps_link_without_ai():
    from app.core.urls import has_link
    assert has_link("maps.app.goo.gl/abc") is True
    assert has_link("https://maps.app.goo.gl/abc") is True
