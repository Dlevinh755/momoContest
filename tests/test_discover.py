"""Khám phá: quán bạn bè đang chia sẻ, xếp hạng, lọc khu vực, lý do và lưu về thư viện."""
import json

import pytest

from app.accounts import users
from app.extraction import jobs
from app.extraction.schema import Extraction, Place
from app.places import library, shared
from app.social import service as social

from .test_chat import PW, as_user, client, friends, make_friends, people  # noqa: F401  (fixtures)


def place(name, district="Quận 1", city="TP.HCM", addr="12 Nguyễn Huệ"):
    full = f"{addr}, {district}" if addr else None
    return Place(name=name, address=full, district=district, city=city, category="quán ăn", review="Rất ngon",
                 confidence=0.9, timestamps=["00:10"], evidence=["onscreen"])


def keep(user, name, stars=None, comment=None, note=None, **kw):
    """`user` lưu một quán (qua một video riêng) và có thể chấm sao. Trả id quán trong thư viện của user."""
    url = f"https://youtu.be/{user.id}-{name.encode().hex()}"
    jid = jobs.create_job(url)
    jobs.update_job(jid, "done", result=Extraction(places=[place(name, **kw)], title=f"Video {name}", thumbnail="t.jpg",
                                                  transcript="LỜI NÓI NỘI BỘ"))
    iid = library.add_to_library(user.id, url, jid)
    shared.sync_job(jid, resurrect=True)
    if note:
        library.set_note(user.id, iid, note)
    up = next(e for e in shared.list_places(user.id) if e["place"]["name"] == name)
    if stars:
        shared.set_rating(user.id, up["id"], stars, comment)
    return up["id"]


def names(resp):
    return [i["card"]["place"]["name"] for i in resp.json()["items"]]


@pytest.fixture
def world(friends):
    """anh là bạn của binh, chi, dung. Trả (anh_session, an, binh, chi, dung)."""
    an, binh, chi, dung = friends
    return as_user("anh"), an, binh, chi, dung


def test_requires_login(client):
    assert client.get("/me/discover").status_code == 401


def test_no_friends_means_nothing_to_discover(client, people):
    stranger = users.create_user("eve", PW, "Eve")
    keep(people[1], "Quán Của Binh", 5)
    r = as_user("eve").get("/me/discover")
    assert r.status_code == 200 and r.json() == {"friends": 0, "items": []} and stranger.id


def test_friends_places_ranked_with_reason(world):
    a, an, binh, chi, dung = world
    keep(binh, "Ốc Oanh", 5, "Ốc tươi, nước chấm đỉnh")
    keep(chi, "Bún Bò", 4)
    keep(dung, "Phở Hòa")                                    # bạn mới lưu, chưa chấm
    r = a.get("/me/discover")
    assert names(r) == ["Ốc Oanh", "Bún Bò", "Phở Hòa"]      # sao cao trước, chưa chấm sau cùng
    by = {i["card"]["place"]["name"]: i for i in r.json()["items"]}
    assert r.json()["friends"] == 3
    assert by["Ốc Oanh"]["reason"] == "Binh chấm 5 sao"
    assert by["Phở Hòa"]["reason"] == "Dung mới lưu quán này"
    oc_ = by["Ốc Oanh"]
    assert oc_["friends_avg"] == 5.0 and oc_["friends_rated"] == 1
    assert oc_["friends"] == [{"id": binh.id, "username": "binh", "display_name": "Binh", "stars": 5,
                               "comment": "Ốc tươi, nước chấm đỉnh"}]
    assert oc_["card"]["source"]["url"] and oc_["card"]["place"]["district"] == "Quận 1"


def test_reason_when_several_friends_rated_same_place(world):
    a, an, binh, chi, dung = world
    keep(binh, "Ốc Oanh", 5)
    keep(chi, "Ốc Oanh", 4)
    (item,) = a.get("/me/discover").json()["items"]            # hai bạn cùng quán → một kết quả
    assert item["reason"] == "Binh và 1 bạn khác chấm trung bình 4,5 sao"
    assert item["friends_avg"] == 4.5 and [f["stars"] for f in item["friends"]] == [5, 4]


def test_newer_beats_older_when_equal(world):
    a, an, binh, *_ = world
    keep(binh, "Quán Cũ")
    keep(binh, "Quán Mới")
    with shared.db.connect() as conn, shared.db._lock:
        conn.execute("UPDATE user_places SET created_at='2020-01-01T00:00:00+00:00' WHERE shared_place_id="
                     "(SELECT id FROM shared_places WHERE name='Quán Cũ')")
    assert names(a.get("/me/discover")) == ["Quán Mới", "Quán Cũ"]


def test_excludes_mine_private_unaddressed_strangers_lowrated(world):
    a, an, binh, chi, dung = world
    eve = users.create_user("eve", PW, "Eve")
    keep(an, "Quán Anh Đã Lưu")
    keep(binh, "Quán Anh Đã Lưu", 5)                          # anh đã lưu → không gợi ý lại
    keep(binh, "Quán Riêng Của Binh", 5)
    shared.set_visibility(binh.id, next(e["id"] for e in shared.list_places(binh.id) if e["place"]["name"] == "Quán Riêng Của Binh"), "private")
    keep(chi, "Quán Chưa Có Địa Chỉ", 5, addr=None, district=None, city=None)
    keep(chi, "Quán Bị Chê", 1)
    keep(chi, "Quán Ổn", 4)
    keep(eve, "Quán Của Người Lạ", 5)
    social.set_default_visibility(dung.id, "private")
    keep(dung, "Quán Mặc Định Riêng Tư", 5)
    assert names(a.get("/me/discover")) == ["Quán Ổn"]


def test_blocking_removes_friend_places(world):
    a, an, binh, *_ = world
    keep(binh, "Ốc Oanh", 5)
    assert names(a.get("/me/discover")) == ["Ốc Oanh"]
    social.block(an.id, binh.id)
    assert names(a.get("/me/discover")) == []


def test_filter_by_city_and_district(world):
    a, an, binh, chi, dung = world
    keep(binh, "Ốc Q4", 5, district="Quận 4", addr="534 Vĩnh Khánh")
    keep(chi, "Bún Q1", 5, district="Quận 1")
    keep(dung, "Phở Hà Nội", 5, district="Đống Đa", city="Hà Nội", addr="1 Tôn Đức Thắng")
    assert set(names(a.get("/me/discover"))) == {"Ốc Q4", "Bún Q1", "Phở Hà Nội"}
    assert names(a.get("/me/discover", params={"district": "Q4"})) == ["Ốc Q4"]            # "Q4" = "Quận 4"
    assert names(a.get("/me/discover", params={"district": "quận 1"})) == ["Bún Q1"]       # không nhầm với Quận 10/11
    assert names(a.get("/me/discover", params={"city": "Hà Nội"})) == ["Phở Hà Nội"]
    assert names(a.get("/me/discover", params={"city": "ha noi", "district": "dong da"})) == ["Phở Hà Nội"]
    assert names(a.get("/me/discover", params={"city": "Đà Nẵng"})) == []
    assert a.get("/me/discover", params={"limit": 1}).json()["items"].__len__() == 1
    assert a.get("/me/discover", params={"limit": 0}).status_code == 422


def test_only_public_projection_is_returned(world):
    a, an, binh, *_ = world
    keep(binh, "Ốc Oanh", 5, "ngon", note="GHI CHÚ RIÊNG TƯ")
    text = json.dumps(a.get("/me/discover").json(), ensure_ascii=False)
    for secret in ("GHI CHÚ RIÊNG TƯ", "LỜI NÓI NỘI BỘ", "evidence", "confidence", "timestamps", "transcript", "note"):
        assert secret not in text
    (item,) = a.get("/me/discover").json()["items"]
    assert "ref" not in item["card"]                          # không lộ id nội bộ trong thư viện của bạn


def test_save_borrows_source_and_then_disappears_from_discover(world):
    a, an, binh, *_ = world
    keep(binh, "Ốc Oanh", 5, "ngon")
    sid = a.get("/me/discover").json()["items"][0]["shared_place_id"]
    assert a.post("/me/discover/save", json={"shared_place_id": sid}).json() == {"outcome": "saved"}
    mine = a.get("/me/places").json()
    assert [p["place"]["name"] for p in mine] == ["Ốc Oanh"] and mine[0]["saved_from"]["username"] == "binh"
    assert mine[0]["stars"] is None and mine[0]["comment"] is None            # không sao chép sao/nhận xét
    assert names(a.get("/me/discover")) == []                                   # đã lưu thì không gợi ý nữa
    assert a.post("/me/discover/save", json={"shared_place_id": sid}).json() == {"outcome": "already"}


def test_cannot_save_places_that_are_not_shared_with_you(world):
    a, an, binh, chi, dung = world
    eve = users.create_user("eve", PW, "Eve")
    keep(eve, "Quán Của Người Lạ", 5)
    keep(binh, "Quán Riêng", 5)
    shared.set_visibility(binh.id, next(e["id"] for e in shared.list_places(binh.id)), "private")
    with shared.db.connect() as conn:
        ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM shared_places")}
    for name in ("Quán Của Người Lạ", "Quán Riêng"):
        assert a.post("/me/discover/save", json={"shared_place_id": ids[name]}).status_code == 404
    assert a.post("/me/discover/save", json={"shared_place_id": 99999}).status_code == 404
    assert a.get("/me/places").json() == []
