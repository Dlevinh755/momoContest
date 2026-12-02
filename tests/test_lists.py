import pytest
from fastapi.testclient import TestClient

from app import api
from app.accounts import users
from app.core import db, ratelimit
from app.extraction import jobs, pipeline
from app.extraction.schema import Extraction, Place
from app.lists import service as lists
from app.places import library, shared
from app.social import service as social

PW = "matkhau-day-du-123"


def oc(name="Ốc Oanh", addr="534 Vĩnh Khánh, Quận 4"):
    return Place(name=name, address=addr, district="Quận 4", category="quán ăn", dishes=["ốc hương"],
                 review="Ốc tươi", confidence=0.93, timestamps=["00:12"], evidence=["onscreen"])


def make_job(url, places):
    jid = jobs.create_job(url)
    jobs.update_job(jid, "done", result=Extraction(places=places, title="Video " + url[-3:], thumbnail="t.jpg",
                                                  transcript="LỜI NÓI NỘI BỘ"))
    return jid


def save(user_id, url, places):
    jid = make_job(url, places)
    iid = library.add_to_library(user_id, url, jid)
    shared.sync_job(jid, resurrect=True)
    return iid


@pytest.fixture
def people():
    ratelimit._hits.clear()
    return [users.create_user(n, PW, n.capitalize()) for n in ("anh", "binh", "chi")]


@pytest.fixture
def client(monkeypatch, people):
    monkeypatch.setattr(pipeline, "run", lambda jid, url: jobs.update_job(
        jid, "done", result=Extraction(places=[oc()])))
    with TestClient(api.app) as c:
        yield c


def as_user(name):
    c = TestClient(api.app)
    assert c.post("/auth/login", json={"username": name, "password": PW}).status_code == 200
    return c


def make_friends(a, b):
    social.send_request(a.id, b.username)
    social.accept_request(b.id, social.list_requests(b.id)["incoming"][0]["id"])


@pytest.fixture
def owner_with_list(client, people):
    """An có 3 quán và một danh sách 'Ốc ngon' chứa 2 quán đầu."""
    an, binh, chi = people
    save(an.id, "https://youtu.be/v01", [oc("Ốc Oanh"), oc("Ốc Đào", "123 Vĩnh Khánh, Quận 4")])
    save(an.id, "https://youtu.be/v02", [Place(name="Cà Phê Muối", address="12 Nguyễn Huệ, Quận 1",
                                               district="Quận 1", category="cafe", confidence=0.9)])
    a = as_user("anh")
    places = {p["place"]["name"]: p["id"] for p in a.get("/me/places").json()}
    lid = a.post("/me/lists", json={"name": "Ốc ngon", "description": "Đi là mê"}).json()["id"]
    assert a.post(f"/me/lists/{lid}/places", json={"place_ids": [places["Ốc Oanh"], places["Ốc Đào"]]}).json() == {"added": 2}
    return a, lid, places


# ---------- quản lý list ----------
def test_create_update_delete_list(client):
    a = as_user("anh")
    assert a.post("/me/lists", json={"name": ""}).status_code == 422
    assert a.post("/me/lists", json={"name": "x" * 81}).status_code == 422
    assert a.post("/me/lists", json={"name": "   "}).status_code == 400
    r = a.post("/me/lists", json={"name": "  Date night  "}).json()
    assert r["name"] == "Date night" and r["visibility"] == "private" and r["share_token"] is None and r["count"] == 0
    lid = r["id"]
    u = a.patch(f"/me/lists/{lid}", json={"name": "Hẹn hò", "description": "mô tả", "show_ratings": True}).json()
    assert (u["name"], u["description"], u["show_ratings"]) == ("Hẹn hò", "mô tả", True)
    assert a.patch(f"/me/lists/{lid}", json={"description": None}).json()["description"] is None  # xoá mô tả
    assert a.patch(f"/me/lists/{lid}", json={"name": ""}).status_code == 400
    assert a.patch(f"/me/lists/{lid}", json={"visibility": "public"}).status_code == 400
    assert [x["name"] for x in a.get("/me/lists").json()] == ["Hẹn hò"]
    assert a.delete(f"/me/lists/{lid}").status_code == 204
    assert a.get("/me/lists").json() == [] and a.get(f"/me/lists/{lid}").status_code == 404
    assert a.delete(f"/me/lists/{lid}").status_code == 404


def test_list_count_limit(client, monkeypatch):
    monkeypatch.setattr(lists, "MAX_LISTS", 2)
    a = as_user("anh")
    assert a.post("/me/lists", json={"name": "a1"}).status_code == 201
    assert a.post("/me/lists", json={"name": "a2"}).status_code == 201
    assert a.post("/me/lists", json={"name": "a3"}).status_code == 409


def test_only_owner_can_change_a_list(owner_with_list):
    a, lid, places = owner_with_list
    b = as_user("binh")
    assert b.patch(f"/me/lists/{lid}", json={"name": "hack"}).status_code == 404
    assert b.delete(f"/me/lists/{lid}").status_code == 404
    assert b.post(f"/me/lists/{lid}/places", json={"place_ids": [1]}).status_code == 404
    assert b.delete(f"/me/lists/{lid}/places/{places['Ốc Oanh']}").status_code == 404
    assert b.get(f"/me/lists/{lid}").status_code == 404                      # list riêng tư
    assert a.get(f"/me/lists/{lid}").json()["list"]["name"] == "Ốc ngon"


def test_add_remove_places_and_order(owner_with_list):
    a, lid, places = owner_with_list
    view = a.get(f"/me/lists/{lid}").json()
    assert [c["place"]["name"] for c in view["places"]] == ["Ốc Oanh", "Ốc Đào"]
    assert a.post(f"/me/lists/{lid}/places", json={"place_ids": [places["Ốc Oanh"]]}).json() == {"added": 0}  # trùng
    assert a.post(f"/me/lists/{lid}/places", json={"place_ids": [places["Cà Phê Muối"]]}).json() == {"added": 1}
    assert [c["place"]["name"] for c in a.get(f"/me/lists/{lid}").json()["places"]][-1] == "Cà Phê Muối"
    assert a.post(f"/me/lists/{lid}/places", json={"place_ids": [99999]}).status_code == 404   # quán không phải của mình
    assert a.delete(f"/me/lists/{lid}/places/{places['Ốc Oanh']}").status_code == 204
    assert a.get("/me/lists").json()[0]["count"] == 2
    # bỏ lưu quán thì quán cũng biến khỏi list; lưu lại thì quay về
    pid = places["Ốc Đào"]
    a.delete(f"/me/places/{pid}")
    assert [c["place"]["name"] for c in a.get(f"/me/lists/{lid}").json()["places"]] == ["Cà Phê Muối"]
    assert pid not in a.get("/me/lists").json()[0]["place_ids"]


def test_other_users_places_cannot_be_added(owner_with_list, people):
    a, lid, _ = owner_with_list
    save(people[1].id, "https://youtu.be/v09", [oc("Quán Của Bình", "9 Lê Lợi, Quận 1")])
    bid = shared.list_places(people[1].id)[0]["id"]
    assert a.post(f"/me/lists/{lid}/places", json={"place_ids": [bid]}).status_code == 404


def test_place_count_limit(client, monkeypatch, people):
    monkeypatch.setattr(lists, "MAX_PLACES", 1)
    save(people[0].id, "https://youtu.be/v01", [oc("Ốc Oanh"), oc("Ốc Đào", "123 Vĩnh Khánh, Quận 4")])
    a = as_user("anh")
    ids = [p["id"] for p in a.get("/me/places").json()]
    lid = a.post("/me/lists", json={"name": "x"}).json()["id"]
    assert a.post(f"/me/lists/{lid}/places", json={"place_ids": ids}).status_code == 409


# ---------- xem: bạn bè và link ----------
def test_friends_visibility(owner_with_list, people):
    a, lid, places = owner_with_list
    an, binh, chi = people
    make_friends(an, binh)
    b, c = as_user("binh"), as_user("chi")
    assert b.get(f"/me/friends/{an.id}/lists").json() == []                    # list riêng tư: không thấy
    assert a.patch(f"/me/lists/{lid}", json={"visibility": "friends"}).json()["visibility"] == "friends"
    seen = b.get(f"/me/friends/{an.id}/lists").json()
    assert [x["name"] for x in seen] == ["Ốc ngon"] and seen[0]["count"] == 2 and "share_token" not in seen[0]
    assert b.get(f"/me/lists/{lid}").json()["list"]["owner"]["username"] == "anh"
    assert c.get(f"/me/lists/{lid}").status_code == 404                        # người lạ không xem được qua id
    assert c.get(f"/me/friends/{an.id}/lists").status_code == 404              # không phải bạn
    assert a.get("/me/lists").json()[0]["share_token"] is None                 # 'friends' chưa có link công khai
    social.block(an.id, binh.id)
    assert b.get(f"/me/lists/{lid}").status_code == 404                        # chặn thì hết xem


def test_link_visibility_and_public_view(owner_with_list):
    a, lid, _ = owner_with_list
    anon = TestClient(api.app)
    u = a.patch(f"/me/lists/{lid}", json={"visibility": "link"}).json()
    token = u["share_token"]
    assert len(token) >= 20
    assert a.patch(f"/me/lists/{lid}", json={"visibility": "link"}).json()["share_token"] == token  # giữ nguyên link
    r = anon.get(f"/share/list/{token}")
    assert r.status_code == 200
    data = r.json()
    assert data["list"]["name"] == "Ốc ngon" and data["list"]["count"] == 2 and data["list"]["owner"]["username"] == "anh"
    assert "share_token" not in data["list"] and "visibility" not in data["list"]
    assert [c["place"]["name"] for c in data["places"]] == ["Ốc Oanh", "Ốc Đào"]
    assert anon.get("/share/list/khong-ton-tai-token").status_code == 404
    # đổi link: link cũ chết, link mới sống
    new = a.post(f"/me/lists/{lid}/share-link/regenerate").json()["share_token"]
    assert new != token and anon.get(f"/share/list/{token}").status_code == 404
    assert anon.get(f"/share/list/{new}").status_code == 200
    # tắt chia sẻ: link chết
    a.patch(f"/me/lists/{lid}", json={"visibility": "private"})
    assert anon.get(f"/share/list/{new}").status_code == 404
    assert a.post(f"/me/lists/{lid}/share-link/regenerate").status_code == 409
    # xoá list cũng làm link chết
    token2 = a.patch(f"/me/lists/{lid}", json={"visibility": "link"}).json()["share_token"]
    a.delete(f"/me/lists/{lid}")
    assert anon.get(f"/share/list/{token2}").status_code == 404


def test_link_view_hides_private_data(owner_with_list):
    a, lid, places = owner_with_list
    # sao và nhận xét của chủ list
    a.put(f"/me/places/{places['Ốc Oanh']}/rating", json={"stars": 5, "comment": "nhận xét của chủ"})
    token = a.patch(f"/me/lists/{lid}", json={"visibility": "link"}).json()["share_token"]
    anon = TestClient(api.app)
    body = anon.get(f"/share/list/{token}").text
    for secret in ("nhận xét của chủ", "LỜI NÓI NỘI BỘ", "0.93", "onscreen", "00:12", "stars"):
        assert secret not in body, secret                                       # mặc định tắt: không kèm sao
    card = anon.get(f"/share/list/{token}").json()["places"][0]
    assert set(card["place"]) == set(shared._PUBLIC_FIELDS) and card["source"]["url"] == "https://youtu.be/v01"
    assert "confidence" not in card["place"] and "evidence" not in card["place"] and "timestamps" not in card["place"]
    # bật show_ratings: kèm sao + nhận xét của chủ
    a.patch(f"/me/lists/{lid}", json={"show_ratings": True})
    first = anon.get(f"/share/list/{token}").json()["places"][0]
    assert first["stars"] == 5 and first["comment"] == "nhận xét của chủ"
    # chủ list luôn thấy sao của mình, kể cả khi tắt
    a.patch(f"/me/lists/{lid}", json={"show_ratings": False})
    assert a.get(f"/me/lists/{lid}").json()["places"][0]["stars"] == 5


def test_notes_never_in_shared_view(owner_with_list, people):
    a, lid, _ = owner_with_list
    item = library.list_library(people[0].id)[0]
    library.set_note(people[0].id, item.id, "ghi chú bí mật")
    token = a.patch(f"/me/lists/{lid}", json={"visibility": "link", "show_ratings": True}).json()["share_token"]
    assert "bí mật" not in TestClient(api.app).get(f"/share/list/{token}").text


def test_list_overrides_private_place_visibility(owner_with_list, people):
    a, lid, places = owner_with_list
    make_friends(people[0], people[1])
    a.put(f"/me/places/{places['Ốc Oanh']}/visibility", json={"visibility": "private"})
    a.patch(f"/me/lists/{lid}", json={"visibility": "friends"})
    view = as_user("binh").get(f"/me/lists/{lid}").json()
    assert "Ốc Oanh" in [c["place"]["name"] for c in view["places"]]          # chia sẻ chủ động vượt mức của quán


# ---------- lưu về thư viện ----------
def test_friend_saves_whole_list_and_single_places(owner_with_list, people):
    a, lid, places = owner_with_list
    an, binh, _ = people
    make_friends(an, binh)
    a.put(f"/me/places/{places['Ốc Oanh']}/rating", json={"stars": 5, "comment": "ngon"})
    a.patch(f"/me/lists/{lid}", json={"visibility": "friends", "show_ratings": True})
    b = as_user("binh")
    assert b.post("/me/save", json={"list_id": lid, "place_ids": [places["Ốc Oanh"]]}).json() == {"saved": 1, "already": 0}
    mine = b.get("/me/places").json()
    assert [p["place"]["name"] for p in mine] == ["Ốc Oanh"]
    p = mine[0]
    assert p["stars"] is None and p["comment"] is None                         # sao của chủ list không bị sao chép
    assert p["saved_from"]["username"] == "anh"
    assert p["sources"][0]["item_id"] is None and p["sources"][0]["url"] == "https://youtu.be/v01"
    assert p["id"] != places["Ốc Oanh"]
    assert b.post("/me/save", json={"list_id": lid}).json() == {"saved": 1, "already": 1}   # cả list: 1 mới + 1 đã có
    assert sorted(x["place"]["name"] for x in b.get("/me/places").json()) == ["Ốc Oanh", "Ốc Đào"]
    assert b.post("/me/save", json={"list_id": lid}).json() == {"saved": 0, "already": 2}
    # người nhận chấm sao, bỏ lưu rồi lưu lại
    b.put(f"/me/places/{p['id']}/rating", json={"stars": 3})
    assert b.delete(f"/me/places/{p['id']}").status_code == 204
    assert [x["place"]["name"] for x in b.get("/me/places").json()] == ["Ốc Đào"]
    assert b.post("/me/save", json={"list_id": lid, "place_ids": [places["Ốc Oanh"]]}).json() == {"saved": 1, "already": 0}
    again = {x["place"]["name"]: x for x in b.get("/me/places").json()}["Ốc Oanh"]
    assert again["id"] == p["id"] and again["stars"] == 3                       # khôi phục cùng sao


def test_save_requires_access_and_valid_input(owner_with_list, people):
    a, lid, places = owner_with_list
    an, binh, chi = people
    b, c = as_user("binh"), as_user("chi")
    assert b.post("/me/save", json={"list_id": lid}).status_code == 404         # riêng tư
    a.patch(f"/me/lists/{lid}", json={"visibility": "friends"})
    assert b.post("/me/save", json={"list_id": lid}).status_code == 404         # chưa là bạn
    assert a.post("/me/save", json={"list_id": lid}).status_code == 400         # list của mình
    assert b.post("/me/save", json={}).status_code == 400
    assert b.post("/me/save", json={"list_id": lid, "list_token": "x" * 22}).status_code == 400
    assert b.post("/me/save", json={"list_token": "khong-ton-tai-token-1"}).status_code == 404
    assert b.post("/me/save", json={"place_token": "khong-ton-tai-token-1"}).status_code == 404
    token = a.patch(f"/me/lists/{lid}", json={"visibility": "link"}).json()["share_token"]
    assert c.post("/me/save", json={"list_token": token}).json() == {"saved": 2, "already": 0}  # người lạ có link
    assert c.post("/me/save", json={"list_token": token, "place_ids": [places["Cà Phê Muối"]]}).json() == {"saved": 0, "already": 0}
    assert TestClient(api.app).post("/me/save", json={"list_token": token}).status_code == 401


def test_saving_borrowed_place_survives_owner_changes(owner_with_list, people):
    a, lid, places = owner_with_list
    token = a.patch(f"/me/lists/{lid}", json={"visibility": "link"}).json()["share_token"]
    c = as_user("chi")
    c.post("/me/save", json={"list_token": token})
    # chủ xoá video và list: bản của người nhận vẫn còn
    for item in library.list_library(people[0].id):
        library.remove_from_library(people[0].id, item.id)
    a.delete(f"/me/lists/{lid}")
    names = sorted(x["place"]["name"] for x in c.get("/me/places").json())
    assert names == ["Ốc Oanh", "Ốc Đào"]


def test_borrowed_place_merges_with_own_video_later(client, people):
    an, binh, _ = people
    save(an.id, "https://youtu.be/v01", [oc()])
    a = as_user("anh")
    pid = a.get("/me/places").json()[0]["id"]
    a.put(f"/me/places/{pid}/visibility", json={"visibility": "link"})
    token = a.get("/me/places").json()[0]["share_token"]
    b = as_user("binh")
    assert b.post("/me/save", json={"place_token": token}).json() == {"saved": 1, "already": 0}
    save(binh.id, "https://youtu.be/b01", [oc()])                              # sau đó Bình tự lưu video có cùng quán
    mine = b.get("/me/places").json()
    assert len(mine) == 1 and len(mine[0]["sources"]) == 1 and mine[0]["sources"][0]["item_id"] is not None


# ---------- link xem một quán ----------
def test_single_place_link(client, people):
    an, binh, _ = people
    save(an.id, "https://youtu.be/v01", [oc()])
    a = as_user("anh")
    p = a.get("/me/places").json()[0]
    assert p["share_token"] is None
    a.put(f"/me/places/{p['id']}/rating", json={"stars": 4, "comment": "ngon"})
    assert a.put(f"/me/places/{p['id']}/visibility", json={"visibility": "link"}).status_code == 204
    got = a.get("/me/places").json()[0]
    token = got["share_token"]
    assert got["visibility"] == "link" and len(token) >= 20
    anon = TestClient(api.app)
    data = anon.get(f"/share/place/{token}").json()
    assert data["owner"]["username"] == "anh" and data["card"]["place"]["name"] == "Ốc Oanh"
    assert data["card"]["stars"] == 4 and data["card"]["comment"] == "ngon"      # mức 'link' cho thấy sao của quán
    assert "LỜI NÓI NỘI BỘ" not in anon.get(f"/share/place/{token}").text
    new = a.post(f"/me/places/{p['id']}/share-link/regenerate").json()["share_token"]
    assert new != token and anon.get(f"/share/place/{token}").status_code == 404
    assert anon.get(f"/share/place/{new}").status_code == 200
    a.put(f"/me/places/{p['id']}/visibility", json={"visibility": "friends"})
    assert anon.get(f"/share/place/{new}").status_code == 404                    # rời mức 'link': link chết
    assert a.post(f"/me/places/{p['id']}/share-link/regenerate").status_code == 409
    assert a.get("/me/places").json()[0]["share_token"] is None


def test_removed_place_link_dies(client, people):
    save(people[0].id, "https://youtu.be/v01", [oc()])
    a = as_user("anh")
    pid = a.get("/me/places").json()[0]["id"]
    a.put(f"/me/places/{pid}/visibility", json={"visibility": "link"})
    token = a.get("/me/places").json()[0]["share_token"]
    a.delete(f"/me/places/{pid}")
    assert TestClient(api.app).get(f"/share/place/{token}").status_code == 404


def test_friends_see_link_level_place_like_friends_level(client, people):
    an, binh, _ = people
    make_friends(an, binh)
    save(an.id, "https://youtu.be/v01", [oc()])
    save(binh.id, "https://youtu.be/b01", [oc()])
    shared.set_rating(binh.id, shared.list_places(binh.id)[0]["id"], 4, "ổn")
    shared.set_visibility(binh.id, shared.list_places(binh.id)[0]["id"], "link")
    assert shared.list_places(an.id)[0]["friends"][0]["stars"] == 4
    with pytest.raises(ValueError):
        shared.set_visibility(binh.id, shared.list_places(binh.id)[0]["id"], "public")
    assert as_user("binh").put("/me/privacy", json={"default_visibility": "link"}).status_code == 400


def test_place_save_by_token(client, people):
    an, binh, chi = people
    save(an.id, "https://youtu.be/v01", [oc()])
    a = as_user("anh")
    pid = a.get("/me/places").json()[0]["id"]
    a.put(f"/me/places/{pid}/visibility", json={"visibility": "link"})
    token = a.get("/me/places").json()[0]["share_token"]
    assert a.post("/me/save", json={"place_token": token}).status_code == 400   # quán của mình
    c = as_user("chi")
    assert c.post("/me/save", json={"place_token": token}).json() == {"saved": 1, "already": 0}
    assert c.post("/me/save", json={"place_token": token}).json() == {"saved": 0, "already": 1}
    assert c.get("/me/places").json()[0]["saved_from"]["username"] == "anh"


# ---------- trang xem trước (Open Graph) ----------
def test_share_pages_have_escaped_open_graph_tags(owner_with_list):
    a, lid, places = owner_with_list
    a.patch(f"/me/lists/{lid}", json={"name": 'Ốc <script>alert("x")</script> & "ngon"', "visibility": "link"})
    token = a.get("/me/lists").json()[0]["share_token"]
    r = TestClient(api.app).get(f"/l/{token}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert '<meta property="og:title"' in r.text and "2 quán" in r.text and "anh" in r.text.lower()
    assert "<script>alert" not in r.text                                         # không chèn HTML thô
    assert "&lt;script&gt;" in r.text
    assert TestClient(api.app).get("/l/khong-ton-tai-token-1").status_code == 404
    assert "không hợp lệ" in TestClient(api.app).get("/l/khong-ton-tai-token-1").text.lower()

    a.put(f"/me/places/{places['Ốc Oanh']}/visibility", json={"visibility": "link"})
    ptoken = {p["place"]["name"]: p for p in a.get("/me/places").json()}["Ốc Oanh"]["share_token"]
    pr = TestClient(api.app).get(f"/p/{ptoken}")
    assert pr.status_code == 200 and "Ốc Oanh" in pr.text and "og:description" in pr.text
    assert TestClient(api.app).get("/p/khong-ton-tai-token-1").status_code == 404


# ---------- tài khoản bị khoá/xoá, xuất dữ liệu ----------
def test_disabled_owner_links_stop_working(owner_with_list, people):
    a, lid, _ = owner_with_list
    token = a.patch(f"/me/lists/{lid}", json={"visibility": "link"}).json()["share_token"]
    users.update_flags(people[0].id, disabled=True)
    assert TestClient(api.app).get(f"/share/list/{token}").status_code == 404
    assert TestClient(api.app).get(f"/l/{token}").status_code == 404


def test_export_and_delete_account_cover_lists(owner_with_list, people):
    a, lid, _ = owner_with_list
    token = a.patch(f"/me/lists/{lid}", json={"visibility": "link"}).json()["share_token"]
    c = as_user("chi")
    c.post("/me/save", json={"list_token": token})
    data = a.get("/me/export").json()
    assert data["lists"] == [{"name": "Ốc ngon", "description": "Đi là mê", "visibility": "link",
                              "show_ratings": False, "places": ["Ốc Oanh", "Ốc Đào"]}]
    assert a.request("DELETE", "/me/account", json={"password": PW}).status_code == 204
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM lists").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM list_places").fetchone()[0] == 0
    assert TestClient(api.app).get(f"/share/list/{token}").status_code == 404
    saved = c.get("/me/places").json()                                           # bản đã lưu của người khác còn nguyên
    assert sorted(x["place"]["name"] for x in saved) == ["Ốc Oanh", "Ốc Đào"] and saved[0]["saved_from"] is None


def test_requires_login_for_private_endpoints(client):
    anon = TestClient(api.app)
    for method, path in (("get", "/me/lists"), ("post", "/me/lists"), ("get", "/me/lists/1"),
                         ("get", "/me/friends/1/lists")):
        assert getattr(anon, method)(path, **({"json": {"name": "x"}} if method == "post" else {})).status_code == 401, path
