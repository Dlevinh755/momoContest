import pytest
from fastapi.testclient import TestClient

from app import api
from app.accounts import users
from app.core import db, ratelimit
from app.extraction import jobs, pipeline
from app.extraction.schema import Extraction, Place
from app.places import library, shared


def make_job(places: list[Place], url: str = "https://youtu.be/vid1") -> str:
    jid = jobs.create_job(url)
    jobs.update_job(jid, "done", result=Extraction(places=places, title="Video", thumbnail="t.jpg"))
    return jid


def save(user_id: int, jid: str, url: str = "https://youtu.be/vid1") -> int:
    item = library.add_to_library(user_id, url, jid)
    shared.sync_job(jid, resurrect=True)
    return item


def oc(addr="534 Vĩnh Khánh, Quận 4", name="Ốc Oanh", **kw) -> Place:
    return Place(name=name, address=addr, district="Quận 4", confidence=0.9, **kw)


@pytest.fixture
def two_users():
    return users.create_user("anh", "matkhau-an-123"), users.create_user("binh", "matkhau-binh-123")


# ---------- quy tắc nhận diện ----------
def test_helpers():
    assert shared.district_key(Place(name="x", district="Quận 4")) == "q4"
    assert shared.district_key(Place(name="x", address="12 Nguyễn Trãi, Q.10")) == "q10"
    assert shared.district_key(Place(name="x", district="Bình Thạnh")) == "binh thanh"
    assert shared.district_key(Place(name="x")) == ""
    assert shared.house_number("534 Vĩnh Khánh") == "534"
    assert shared.house_number("Số 12/3 Hai Bà Trưng") == "12/3"
    assert shared.house_number("đường Vĩnh Khánh") is None
    assert shared.is_generic("Phở") and shared.is_generic("Quán Ốc") and shared.is_generic("Cà phê")
    assert not shared.is_generic("Ốc Oanh")


def test_same_video_two_users_share_one_place(two_users):
    a, b = two_users
    jid = make_job([Place(name="Phở Thìn")])  # tên chung, không địa chỉ: chỉ gộp được nhờ cùng video
    save(a.id, jid)
    save(b.id, jid)
    pa, pb = shared.list_places(a.id), shared.list_places(b.id)
    assert len(pa) == len(pb) == 1
    assert pa[0]["shared_place_id"] == pb[0]["shared_place_id"]
    assert pa[0]["id"] != pb[0]["id"]  # quán đã lưu là của riêng từng người


def test_same_place_in_two_videos_is_merged(two_users):
    a, _ = two_users
    save(a.id, make_job([oc()], "https://youtu.be/v1"), "https://youtu.be/v1")
    save(a.id, make_job([oc(name="Oc Oanh", review="ngon")], "https://youtu.be/v2"), "https://youtu.be/v2")
    places = shared.list_places(a.id)
    assert len(places) == 1 and len(places[0]["sources"]) == 2


@pytest.mark.parametrize("second", [
    oc(addr="Đường Vĩnh Khánh, Quận 4"),              # thiếu số nhà
    oc(addr="12 Vĩnh Khánh, Quận 4"),                   # số nhà khác (chi nhánh khác)
    oc(addr="534 Vĩnh Khánh, Quận 5").model_copy(update={"district": "Quận 5"}),  # quận khác
    oc(name="Ốc Oanh Quán"),                             # tên khác
])
def test_doubtful_places_stay_separate(two_users, second):
    a, _ = two_users
    save(a.id, make_job([oc()], "https://youtu.be/v1"), "https://youtu.be/v1")
    save(a.id, make_job([second], "https://youtu.be/v2"), "https://youtu.be/v2")
    assert len(shared.list_places(a.id)) == 2


def test_generic_name_is_never_merged_by_text(two_users):
    a, _ = two_users
    p = Place(name="Phở", address="10 Lê Lợi, Quận 1", district="Quận 1")
    save(a.id, make_job([p], "https://youtu.be/v1"), "https://youtu.be/v1")
    save(a.id, make_job([p], "https://youtu.be/v2"), "https://youtu.be/v2")
    assert len(shared.list_places(a.id)) == 2


def test_place_without_name_is_skipped(two_users):
    a, _ = two_users
    save(a.id, make_job([Place(name=None), oc()]))
    assert len(shared.list_places(a.id)) == 1


def test_sync_is_idempotent_and_alias_is_followed(two_users):
    a, _ = two_users
    jid = make_job([oc()])
    save(a.id, jid)
    shared.sync_all()
    shared.sync_all()
    assert len(shared.list_places(a.id)) == 1
    with db.connect() as conn:
        sid = conn.execute("SELECT id FROM shared_places").fetchone()["id"]
        assert shared.canonical(conn, sid) == sid


# ---------- rating, bỏ lưu, khôi phục ----------
def test_rating_remove_and_restore(two_users):
    a, b = two_users
    jid = make_job([oc()])
    save(a.id, jid)
    save(b.id, jid)
    pid = shared.list_places(a.id)[0]["id"]
    assert shared.set_rating(a.id, pid, 4, "  ngon  ")
    got = shared.list_places(a.id)[0]
    assert got["stars"] == 4 and got["comment"] == "ngon" and got["rated_at"]
    assert shared.list_places(b.id)[0]["stars"] is None          # rating là của riêng từng người
    assert not shared.set_rating(b.id, pid, 5, None)              # không chấm hộ người khác
    assert shared.set_rating(a.id, pid, None, "bỏ qua")           # xoá rating
    assert shared.list_places(a.id)[0]["stars"] is None
    shared.set_rating(a.id, pid, 5, None)

    assert shared.remove_place(a.id, pid)                         # bỏ lưu quán
    assert shared.list_places(a.id) == [] and not shared.set_rating(a.id, pid, 3, None)
    assert len(shared.list_places(b.id)) == 1
    shared.sync_job(jid)                                          # đồng bộ nền không được tự khôi phục
    assert shared.list_places(a.id) == []
    save(a.id, jid)                                               # lưu lại video thì quán và rating về lại
    again = shared.list_places(a.id)[0]
    assert again["id"] == pid and again["stars"] == 5


def test_removing_video_hides_places_only_it_provided(two_users):
    a, _ = two_users
    j1 = make_job([oc()], "https://youtu.be/v1")
    j2 = make_job([oc(), oc(name="Ốc Đào", addr="123 Vĩnh Khánh, Quận 4")], "https://youtu.be/v2")
    i1 = save(a.id, j1, "https://youtu.be/v1")
    i2 = save(a.id, j2, "https://youtu.be/v2")
    assert len(shared.list_places(a.id)) == 2
    library.remove_from_library(a.id, i2)
    assert [p["place"]["name"] for p in shared.list_places(a.id)] == ["Ốc Oanh"]  # Ốc Đào chỉ có ở v2
    library.remove_from_library(a.id, i1)
    assert shared.list_places(a.id) == []


# ---------- API ----------
@pytest.fixture
def client(monkeypatch, two_users):
    ratelimit._hits.clear()
    monkeypatch.setattr(pipeline, "run", lambda jid, url: jobs.update_job(
        jid, "done", result=Extraction(places=[oc()])))
    with TestClient(api.app) as c:
        yield c


def login(c, u, p):
    assert c.post("/auth/login", json={"username": u, "password": p}).status_code == 200


def test_api_places_rating_flow(client):
    login(client, "anh", "matkhau-an-123")
    assert client.post("/extract", json={"url": "https://youtu.be/vid9"}).status_code == 202
    places = client.get("/me/places").json()
    assert len(places) == 1 and places[0]["place"]["name"] == "Ốc Oanh" and places[0]["stars"] is None
    pid = places[0]["id"]
    assert places[0]["sources"][0]["url"] == "https://youtu.be/vid9"

    assert client.put(f"/me/places/{pid}/rating", json={"stars": 0}).status_code == 422
    assert client.put(f"/me/places/{pid}/rating", json={"stars": 6}).status_code == 422
    assert client.put(f"/me/places/{pid}/rating", json={"stars": 5, "comment": "x" * 301}).status_code == 422
    assert client.put(f"/me/places/{pid}/rating", json={"stars": 5, "comment": "ngon"}).status_code == 204
    got = client.get("/me/places").json()[0]
    assert got["stars"] == 5 and got["comment"] == "ngon"
    assert client.delete(f"/me/places/{pid}/rating").status_code == 204
    assert client.get("/me/places").json()[0]["stars"] is None

    client.put(f"/me/places/{pid}/rating", json={"stars": 3})
    assert client.delete(f"/me/places/{pid}").status_code == 204
    assert client.get("/me/places").json() == []
    assert client.delete(f"/me/places/{pid}").status_code == 404
    assert client.put(f"/me/places/{pid}/rating", json={"stars": 3}).status_code == 404

    client.post("/extract", json={"url": "https://youtu.be/vid9"})  # lưu lại → khôi phục cùng rating
    again = client.get("/me/places").json()
    assert len(again) == 1 and again[0]["stars"] == 3


def test_api_cannot_touch_other_users_places(client):
    login(client, "anh", "matkhau-an-123")
    client.post("/extract", json={"url": "https://youtu.be/vid9"})
    pid = client.get("/me/places").json()[0]["id"]
    client.post("/auth/logout")
    login(client, "binh", "matkhau-binh-123")
    assert client.put(f"/me/places/{pid}/rating", json={"stars": 1}).status_code == 404
    assert client.delete(f"/me/places/{pid}").status_code == 404
    assert client.get("/me/places").json() == []
