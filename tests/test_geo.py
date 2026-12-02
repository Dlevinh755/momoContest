"""P6: toạ độ chính xác / ước lượng của quán, tra OSM cho quán từ video chưa có toạ độ."""
import pytest
from fastapi.testclient import TestClient

from app import api
from app.accounts import users
from app.core import db, ratelimit
from app.extraction import jobs
from app.extraction.schema import Extraction, Place, PlaceCandidate
from app.places import library, resolver, shared


@pytest.fixture
def user():
    return users.create_user("anh", "matkhau-an-123")


@pytest.fixture
def osm(monkeypatch):
    """Giả OSM: bảng {chuỗi địa chỉ chứa → (lat, lon)}; ghi lại các truy vấn."""
    state = {"table": {}, "queries": []}

    def geocode(q):
        state["queries"].append(q)
        for key, pos in state["table"].items():
            if key in q:
                return pos
        return None
    monkeypatch.setattr(resolver, "geocode_address", geocode)
    monkeypatch.setattr(resolver, "reverse_geocode", lambda lat, lon: None)
    return state


def video_place(u, url, **kw):
    base = dict(name="Quán", address="194 Tuệ Tĩnh", district="Quận 11", confidence=0.9)
    base.update(kw)
    jid = jobs.create_job(url)
    jobs.update_job(jid, "done", result=Extraction(places=[Place(**base)], title="V", platform="tiktok"))
    library.add_to_library(u.id, url, jid)
    shared.sync_job(jid, resurrect=True)
    return next(e for e in shared.list_places(u.id) if e["place"]["name"] == base["name"])


# ---------- độ chính xác ----------
def test_resolver_coordinates_are_exact(user):
    e = video_place(user, "https://youtu.be/a", lat=10.76, lon=106.65, place_id="google:1", match=0.9)
    assert e["geo"] == {"lat": 10.76, "lon": 106.65, "precision": "exact"} and e["locatable"] is False


def test_video_place_with_address_only_is_locatable(user):
    e = video_place(user, "https://youtu.be/a")
    assert e["geo"] is None and e["geo_tried"] is False and e["locatable"] is True


def test_video_place_without_address_is_never_locatable(user):
    e = video_place(user, "https://youtu.be/a", address=None, district=None)
    assert e["geo"] is None and e["locatable"] is False


def test_gps_spot_is_exact_and_address_geocoded_spot_is_approx(user):
    gps = shared.create_manual(user.id, name="GPS", lat=10.7, lon=106.7)
    est = shared.create_manual(user.id, name="Địa chỉ", address="9 A, Quận 4", lat=10.8, lon=106.6, geo_source="osm")
    by = {e["id"]: e for e in shared.list_places(user.id)}
    assert by[gps]["geo"]["precision"] == "exact" and by[est]["geo"]["precision"] == "approx"
    assert by[gps]["locatable"] is False and by[est]["locatable"] is False


def test_chosen_branch_coordinates_are_exact(user):
    cands = [PlaceCandidate(place_id="google:B", name="Chi nhánh B", address="12 Hai Bà Trưng", lat=10.78, lon=106.70, score=0.8)]
    e = video_place(user, "https://youtu.be/a", candidates=cands)
    shared.correct_place(user.id, e["id"], candidate_index=0)
    g = shared.list_places(user.id)[0]["geo"]
    assert g == {"lat": 10.78, "lon": 106.70, "precision": "exact"}


# ---------- tra OSM ----------
def test_locate_missing_stores_approx_position(user, osm):
    osm["table"]["194 Tuệ Tĩnh"] = (10.7612, 106.6531)
    e = video_place(user, "https://youtu.be/a")
    assert shared.locate_missing(user.id) == {"located": 1, "missed": 0, "remaining": 0}
    got = shared.list_places(user.id)[0]
    assert got["geo"] == {"lat": 10.7612, "lon": 106.6531, "precision": "approx"} and got["locatable"] is False
    assert got["place"]["lat"] is None                      # dữ liệu của job không bị đổi
    assert osm["queries"] == ["194 Tuệ Tĩnh, Quận 11"]       # địa chỉ + quận (không lặp nếu đã có trong địa chỉ)
    assert shared.locate_missing(user.id) == {"located": 0, "missed": 0, "remaining": 0}
    assert len(osm["queries"]) == 1                          # không tra lại


def test_miss_is_remembered_but_new_address_is_retried(user, osm):
    e = video_place(user, "https://youtu.be/a")
    assert shared.locate_missing(user.id) == {"located": 0, "missed": 1, "remaining": 0}
    got = shared.list_places(user.id)[0]
    assert got["geo"] is None and got["geo_tried"] is True and got["locatable"] is False
    shared.locate_missing(user.id)
    assert len(osm["queries"]) == 1                          # không tự thử lại với cùng địa chỉ
    osm["table"]["99 Khánh Hội"] = (10.76, 106.70)
    shared.correct_place(user.id, e["id"], name="Quán", address="99 Khánh Hội, Quận 4")   # sửa địa chỉ
    after = shared.list_places(user.id)[0]
    assert after["locatable"] is True and after["geo_tried"] is False
    assert shared.locate_missing(user.id)["located"] == 1
    assert shared.list_places(user.id)[0]["geo"]["precision"] == "approx"


def test_result_outside_vietnam_is_rejected(user, osm):
    osm["table"]["194 Tuệ Tĩnh"] = (48.85, 2.35)             # Paris
    video_place(user, "https://youtu.be/a")
    assert shared.locate_missing(user.id)["missed"] == 1
    assert shared.list_places(user.id)[0]["geo"] is None


def test_batch_limit_and_remaining(user, osm):
    osm["table"]["Tuệ Tĩnh"] = (10.76, 106.65)
    for i in range(5):
        video_place(user, f"https://youtu.be/v{i}", name=f"Quán {i}", address=f"{i} Tuệ Tĩnh")
    assert shared.locate_missing(user.id, limit=2) == {"located": 2, "missed": 0, "remaining": 3}
    assert shared.locate_missing(user.id, limit=10) == {"located": 3, "missed": 0, "remaining": 0}


def test_other_users_places_are_not_touched(user, osm):
    other = users.create_user("binh", "matkhau-binh-123")
    osm["table"]["Tuệ Tĩnh"] = (10.76, 106.65)
    video_place(other, "https://youtu.be/a")
    video_place(user, "https://youtu.be/b", name="Quán của anh")
    assert shared.locate_missing(user.id)["located"] == 1
    assert shared.list_places(other.id)[0]["geo"] is None


def test_manual_address_spot_created_by_api_is_approx(user, osm):
    ratelimit._hits.clear()
    osm["table"]["9 Khánh Hội"] = (10.7601, 106.7002)
    with TestClient(api.app) as c:
        c.post("/auth/login", json={"username": "anh", "password": "matkhau-an-123"})
        e = c.post("/me/places/manual", json={"address": "9 Khánh Hội, Quận 4"}).json()
        assert e["geo"]["precision"] == "approx"
        far = c.post("/me/places/manual", json={"address": "Paris"}).json()   # ngoài Việt Nam: không ghim
        assert far["geo"] is None and far["place"]["lat"] is None


def test_copied_manual_spot_keeps_precision(user, osm):
    friend = users.create_user("binh", "matkhau-binh-123")
    upid = shared.create_manual(user.id, name="Ốc", address="9 A, Quận 4", lat=10.7, lon=106.7, geo_source="osm")
    assert shared.save_borrowed(friend.id, upid) == "saved"
    assert shared.list_places(friend.id)[0]["geo"]["precision"] == "approx"
    exact = shared.create_manual(user.id, name="GPS", address="1 B, Quận 4", lat=10.7, lon=106.7)
    shared.save_borrowed(friend.id, exact)
    assert {e["place"]["name"]: e["geo"]["precision"] for e in shared.list_places(friend.id)} == {"Ốc": "approx", "GPS": "exact"}


def test_delete_account_removes_geo_rows(user, osm):
    osm["table"]["Tuệ Tĩnh"] = (10.76, 106.65)
    video_place(user, "https://youtu.be/a")
    shared.locate_missing(user.id)
    shared.delete_user_places(user.id)
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM user_place_geo").fetchone()[0] == 0


# ---------- API ----------
def test_api_locate_and_daily_cap(monkeypatch, user, osm):
    ratelimit._hits.clear()
    osm["table"]["Tuệ Tĩnh"] = (10.76, 106.65)
    video_place(user, "https://youtu.be/a")
    monkeypatch.setattr("app.places.router.MAX_LOCATE_CALLS_PER_DAY", 1)
    with TestClient(api.app) as c:
        assert c.post("/me/places/locate").status_code == 401
        c.post("/auth/login", json={"username": "anh", "password": "matkhau-an-123"})
        r = c.post("/me/places/locate")
        assert r.status_code == 200 and r.json() == {"located": 1, "missed": 0, "remaining": 0}
        assert c.get("/me/places").json()[0]["geo"]["precision"] == "approx"
        assert c.post("/me/places/locate").status_code == 429         # hết hạn mức ngày
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM user_events WHERE type='places_located'").fetchone()[0] == 1


def test_api_locate_with_nothing_to_do_is_free(monkeypatch, user, osm):
    ratelimit._hits.clear()
    monkeypatch.setattr("app.places.router.MAX_LOCATE_CALLS_PER_DAY", 1)
    with TestClient(api.app) as c:
        c.post("/auth/login", json={"username": "anh", "password": "matkhau-an-123"})
        for _ in range(3):
            assert c.post("/me/places/locate").json() == {"located": 0, "missed": 0, "remaining": 0}
