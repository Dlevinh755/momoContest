import pytest
from fastapi.testclient import TestClient

from app import api
from app.accounts import users
from app.core import appsettings, db, mailer, ratelimit
from app.core.config import get_settings
from app.extraction import jobs, pipeline
from app.extraction.schema import Extraction, Place
from app.places import library, shared
from app.social import service as social

PW = "matkhau-day-du-123"


def make_job(url, places):
    jid = jobs.create_job(url)
    jobs.update_job(jid, "done", result=Extraction(places=places, title="Video"))
    return jid


def save(user_id, jid, url):
    library.add_to_library(user_id, url, jid)
    shared.sync_job(jid, resurrect=True)


def oc(addr="534 Vĩnh Khánh, Quận 4"):
    return Place(name="Ốc Oanh", address=addr, district="Quận 4", confidence=0.9)


@pytest.fixture
def people():
    ratelimit._hits.clear()
    return [users.create_user(n, PW, n.capitalize()) for n in ("anh", "binh", "chi")]


@pytest.fixture
def client(monkeypatch, people):
    mailer.outbox.clear()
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


# ---------- lời mời kết bạn ----------
def test_request_accept_and_list(client, people):
    an, binh, _ = people
    a, b = as_user("anh"), as_user("binh")
    assert a.post("/me/friends/requests", json={"username": "BINH"}).json()["status"] == "request_sent"
    assert a.get("/me/friends").json()["outgoing"][0]["user"]["username"] == "binh"
    inc = b.get("/me/friends").json()["incoming"]
    assert inc[0]["user"]["username"] == "anh" and b.get("/me/friends/summary").json() == {"friends": 0, "incoming": 1}
    assert a.post(f"/me/friends/requests/{inc[0]['id']}/accept").status_code == 404  # người gửi không tự chấp nhận được
    assert b.post(f"/me/friends/requests/{inc[0]['id']}/accept").json()["username"] == "anh"
    assert [f["username"] for f in a.get("/me/friends").json()["friends"]] == ["binh"]
    assert [f["username"] for f in b.get("/me/friends").json()["friends"]] == ["anh"]
    assert a.get("/me/friends").json()["outgoing"] == []
    assert a.post("/me/friends/requests", json={"username": "binh"}).status_code == 409  # đã là bạn


def test_request_edge_cases(client, people):
    a = as_user("anh")
    assert a.post("/me/friends/requests", json={"username": "anh"}).status_code == 400
    assert a.post("/me/friends/requests", json={"username": "khong-co"}).status_code == 404
    assert a.post("/me/friends/requests", json={"username": "binh"}).status_code == 201
    assert a.post("/me/friends/requests", json={"username": "binh"}).status_code == 201  # lặp lại không tạo thêm
    assert len(a.get("/me/friends").json()["outgoing"]) == 1


def test_mutual_requests_become_friends(client, people):
    a, b = as_user("anh"), as_user("binh")
    a.post("/me/friends/requests", json={"username": "binh"})
    assert b.post("/me/friends/requests", json={"username": "anh"}).json()["status"] == "friends"
    assert len(a.get("/me/friends").json()["friends"]) == 1 and b.get("/me/friends").json()["incoming"] == []


def test_decline_cancel_and_remove(client, people):
    a, b, c = as_user("anh"), as_user("binh"), as_user("chi")
    a.post("/me/friends/requests", json={"username": "binh"})
    rid = b.get("/me/friends").json()["incoming"][0]["id"]
    assert b.post(f"/me/friends/requests/{rid}/decline").status_code == 204
    assert a.get("/me/friends").json()["outgoing"] == []
    a.post("/me/friends/requests", json={"username": "chi"})
    rid = a.get("/me/friends").json()["outgoing"][0]["id"]
    assert c.delete(f"/me/friends/requests/{rid}").status_code == 404   # người nhận không "huỷ" được
    assert a.delete(f"/me/friends/requests/{rid}").status_code == 204
    make_friends(*people[:2])
    uid = people[1].id
    assert a.delete(f"/me/friends/{uid}").status_code == 204
    assert a.delete(f"/me/friends/{uid}").status_code == 404
    assert b.get("/me/friends").json()["friends"] == []


def test_daily_request_limit(client, people, monkeypatch):
    monkeypatch.setattr(social, "DAILY_REQUESTS", 2)
    for n in ("u1xx", "u2xx", "u3xx"):
        users.create_user(n, PW)
    a = as_user("anh")
    assert a.post("/me/friends/requests", json={"username": "u1xx"}).status_code == 201
    assert a.post("/me/friends/requests", json={"username": "u2xx"}).status_code == 201
    assert a.post("/me/friends/requests", json={"username": "u3xx"}).status_code == 429


def test_search_is_exact_only(client, people):
    a = as_user("anh")
    assert a.get("/me/friends/search", params={"username": "binh"}).json()["relation"] == "none"
    assert a.get("/me/friends/search", params={"username": "bin"}).status_code == 404  # không dò theo tiền tố
    assert a.get("/me/friends/search", params={"username": "anh"}).status_code == 404   # chính mình
    a.post("/me/friends/requests", json={"username": "binh"})
    assert a.get("/me/friends/search", params={"username": "binh"}).json()["relation"] == "request_sent"
    assert as_user("binh").get("/me/friends/search", params={"username": "anh"}).json()["relation"] == "request_received"


# ---------- chặn, báo cáo ----------
def test_block_removes_friendship_and_hides_users(client, people):
    an, binh, _ = people
    make_friends(an, binh)
    a, b = as_user("anh"), as_user("binh")
    assert a.put(f"/me/blocks/{binh.id}").status_code == 204
    assert a.get("/me/friends").json()["friends"] == []
    assert b.get("/me/friends").json()["friends"] == []
    # cả hai chiều đều không tìm thấy, không gửi được lời mời, và lỗi giống hệt "không tồn tại"
    assert a.get("/me/friends/search", params={"username": "binh"}).status_code == 404
    assert b.get("/me/friends/search", params={"username": "anh"}).status_code == 404
    assert b.post("/me/friends/requests", json={"username": "anh"}).status_code == 404
    assert a.post("/me/friends/requests", json={"username": "binh"}).status_code == 404
    assert [x["username"] for x in a.get("/me/blocks").json()] == ["binh"]
    assert b.get("/me/blocks").json() == []
    assert a.delete(f"/me/blocks/{binh.id}").status_code == 204
    assert a.post("/me/friends/requests", json={"username": "binh"}).status_code == 201
    assert a.put(f"/me/blocks/{an.id}").status_code == 400
    assert a.put("/me/blocks/9999").status_code == 404


def test_block_cancels_pending_requests(client, people):
    an, binh, _ = people
    social.send_request(binh.id, "anh")
    as_user("anh").put(f"/me/blocks/{binh.id}")
    assert social.list_requests(an.id)["incoming"] == [] and social.list_requests(binh.id)["outgoing"] == []


def test_report_and_admin_resolution(client, people):
    an, binh, _ = people
    users.create_user("quantri", "admin-matkhau-123", is_admin=True)
    a = as_user("anh")
    assert a.post("/me/reports", json={"user_id": binh.id, "reason": "khong-hop-le"}).status_code == 400
    assert a.post("/me/reports", json={"user_id": an.id, "reason": "spam"}).status_code == 400
    assert a.post("/me/reports", json={"user_id": 9999, "reason": "spam"}).status_code == 404
    assert a.post("/me/reports", json={"user_id": binh.id, "reason": "quay_roi", "detail": "nhắn tin làm phiền"}).status_code == 201
    assert a.get("/admin/reports").status_code == 403

    adm = TestClient(api.app)
    assert adm.post("/auth/login", json={"username": "quantri", "password": "admin-matkhau-123"}).status_code == 200
    reports = adm.get("/admin/reports").json()
    assert reports[0]["reporter"]["username"] == "anh" and reports[0]["reported"]["username"] == "binh"
    assert reports[0]["reason"] == "quay_roi" and reports[0]["open_reports_against"] == 1
    assert adm.get("/admin/overview").json()["open_reports"] == 1
    assert adm.post(f"/admin/reports/{reports[0]['id']}/resolve").status_code == 204
    assert adm.post(f"/admin/reports/{reports[0]['id']}/resolve").status_code == 404
    assert adm.get("/admin/reports").json() == []
    assert adm.get("/admin/reports", params={"resolved": True}).json()[0]["resolved_at"]


# ---------- link mời ----------
def test_invite_link_for_existing_users(client, people):
    an, binh, _ = people
    a, b = as_user("anh"), as_user("binh")
    code = a.get("/me/invite").json()["code"]
    assert len(code) >= 10 and a.get("/me/invite").json()["code"] == code  # ổn định
    anon = TestClient(api.app)
    assert anon.get(f"/invite/{code}").json() == {"username": "anh", "display_name": "Anh"}
    assert anon.get("/invite/ma-sai-khong-ton-tai").status_code == 404
    assert a.post("/me/invite/accept", json={"code": code}).status_code == 400    # link của chính mình
    assert b.post("/me/invite/accept", json={"code": code}).json()["username"] == "anh"
    assert social.are_friends(an.id, binh.id)
    new = a.post("/me/invite/regenerate").json()["code"]
    assert new != code and anon.get(f"/invite/{code}").status_code == 404           # mã cũ vô hiệu
    assert as_user("chi").post("/me/invite/accept", json={"code": code}).status_code == 404


def test_invite_blocked_inviter(client, people):
    an, binh, _ = people
    code = social.get_invite(an.id)
    social.block(an.id, binh.id)
    assert as_user("binh").post("/me/invite/accept", json={"code": code}).status_code == 404


def test_invite_only_signup_mode(client, people):
    an = people[0]
    appsettings.set_signup_mode("invite")
    anon = TestClient(api.app)
    assert anon.get("/auth/signup-status").json() == {"open": False, "mode": "invite"}
    body = {"email": "moi@example.com", "username": "nguoimoi", "password": PW, "accept_terms": True}
    assert anon.post("/auth/signup", json=body).status_code == 403                                   # không có mã
    assert anon.post("/auth/signup", json={**body, "invite": "ma-sai-khong-ton-tai"}).status_code == 403
    code = social.get_invite(an.id)
    r = anon.post("/auth/signup", json={**body, "invite": code})
    assert r.status_code == 201
    new = users.find_by_username("nguoimoi")
    assert social.are_friends(an.id, new.id)                                                       # tự thành bạn


def test_open_signup_with_invite_also_friends(client, people):
    appsettings.set_signup_mode("open")
    code = social.get_invite(people[0].id)
    body = {"email": "moi@example.com", "username": "nguoimoi", "password": PW, "accept_terms": True}
    assert TestClient(api.app).post("/auth/signup", json={**body, "invite": code}).status_code == 201
    assert social.are_friends(people[0].id, users.find_by_username("nguoimoi").id)
    # mã sai ở chế độ mở: vẫn đăng ký được, chỉ là không thành bạn
    body2 = {**body, "email": "moi2@example.com", "username": "nguoimoi2", "invite": "ma-sai-khong-ton-tai"}
    assert TestClient(api.app).post("/auth/signup", json=body2).status_code == 201


def test_admin_signup_modes(client, people):
    users.create_user("quantri", "admin-matkhau-123", is_admin=True)
    adm = TestClient(api.app)
    adm.post("/auth/login", json={"username": "quantri", "password": "admin-matkhau-123"})
    assert adm.put("/admin/signup", json={"mode": "invite"}).json() == {"mode": "invite", "open": False}
    assert adm.get("/admin/overview").json()["signup_mode"] == "invite"
    assert adm.get("/admin/overview").json()["signup_open"] is False
    assert adm.put("/admin/signup", json={"mode": "bat-ky"}).status_code == 400
    assert adm.put("/admin/signup", json={}).status_code == 400
    assert adm.put("/admin/signup", json={"open": True}).json()["mode"] == "open"        # cách gọi cũ vẫn chạy
    assert adm.put("/admin/signup", json={"open": False}).json()["mode"] == "closed"


# ---------- mức hiển thị và sao của bạn bè ----------
def test_friends_see_ratings_on_the_same_place(client, people):
    an, binh, chi = people
    make_friends(an, binh)
    for u, stars, comment in ((an, 5, "tuyệt"), (binh, 3, "tạm"), (chi, 1, "tệ")):
        save(u.id, make_job(f"https://youtu.be/{u.username}", [oc()]), f"https://youtu.be/{u.username}")
        shared.set_rating(u.id, shared.list_places(u.id)[0]["id"], stars, comment)
    mine = shared.list_places(an.id)[0]
    assert [(f["username"], f["stars"], f["comment"]) for f in mine["friends"]] == [("binh", 3, "tạm")]  # chi chưa là bạn
    assert mine["friends_avg"] == 3.0 and mine["friends_rated"] == 1 and mine["stars"] == 5
    make_friends(an, chi)
    mine = shared.list_places(an.id)[0]
    assert [f["username"] for f in mine["friends"]] == ["binh", "chi"]       # sắp theo sao cao trước
    assert mine["friends_avg"] == 2.0 and mine["friends_rated"] == 2
    assert "email" not in mine["friends"][0] and "password" not in str(mine)


def test_friend_who_saved_without_rating_is_listed_but_not_averaged(client, people):
    an, binh, _ = people
    make_friends(an, binh)
    save(an.id, make_job("https://youtu.be/a", [oc()]), "https://youtu.be/a")
    save(binh.id, make_job("https://youtu.be/b", [oc()]), "https://youtu.be/b")
    p = shared.list_places(an.id)[0]
    assert [f["username"] for f in p["friends"]] == ["binh"] and p["friends"][0]["stars"] is None
    assert p["friends_avg"] is None and p["friends_rated"] == 0


def test_visibility_default_override_and_private(client, people):
    an, binh, _ = people
    make_friends(an, binh)
    save(an.id, make_job("https://youtu.be/a", [oc()]), "https://youtu.be/a")
    save(binh.id, make_job("https://youtu.be/b", [oc()]), "https://youtu.be/b")
    bp = shared.list_places(binh.id)[0]["id"]
    shared.set_rating(binh.id, bp, 4, "ngon")
    assert shared.list_places(an.id)[0]["friends"][0]["stars"] == 4          # mặc định: bạn bè thấy

    b = as_user("binh")
    assert b.get("/me/privacy").json() == {"default_visibility": "friends"}
    assert b.put("/me/privacy", json={"default_visibility": "private"}).status_code == 200
    assert shared.list_places(an.id)[0]["friends"] == []                      # đặt chung là riêng tư
    assert b.get("/me/places").json()[0]["effective_visibility"] == "private"

    assert b.put(f"/me/places/{bp}/visibility", json={"visibility": "friends"}).status_code == 204
    assert shared.list_places(an.id)[0]["friends"][0]["comment"] == "ngon"   # ghi đè riêng quán này
    assert b.get("/me/places").json()[0]["visibility"] == "friends"
    assert b.put(f"/me/places/{bp}/visibility", json={"visibility": None}).status_code == 204
    assert shared.list_places(an.id)[0]["friends"] == []                      # về lại theo cài đặt chung
    assert b.put(f"/me/places/{bp}/visibility", json={"visibility": "public"}).status_code == 400
    assert b.put("/me/privacy", json={"default_visibility": "public"}).status_code == 400
    assert as_user("anh").put(f"/me/places/{bp}/visibility", json={"visibility": "friends"}).status_code == 404


def test_removed_or_unfriended_or_blocked_are_not_visible(client, people):
    an, binh, _ = people
    make_friends(an, binh)
    save(an.id, make_job("https://youtu.be/a", [oc()]), "https://youtu.be/a")
    save(binh.id, make_job("https://youtu.be/b", [oc()]), "https://youtu.be/b")
    bp = shared.list_places(binh.id)[0]["id"]
    assert len(shared.list_places(an.id)[0]["friends"]) == 1
    shared.remove_place(binh.id, bp)                                          # bạn bỏ lưu quán
    assert shared.list_places(an.id)[0]["friends"] == []
    save(binh.id, make_job("https://youtu.be/b", [oc()]), "https://youtu.be/b")
    assert len(shared.list_places(an.id)[0]["friends"]) == 1
    social.remove_friend(an.id, binh.id)
    assert shared.list_places(an.id)[0]["friends"] == []


def test_place_without_address_is_not_shared_with_friends(client, people):
    an, binh, _ = people
    make_friends(an, binh)
    p = Place(name="Quán Không Địa Chỉ Rõ", confidence=0.9)
    save(an.id, make_job("https://youtu.be/a", [p]), "https://youtu.be/a")
    save(binh.id, make_job("https://youtu.be/a", [p]), "https://youtu.be/a")  # cùng video → cùng quán chung
    assert shared.list_places(an.id)[0]["friends"] == []


def test_notes_are_never_exposed(client, people):
    an, binh, _ = people
    make_friends(an, binh)
    save(an.id, make_job("https://youtu.be/a", [oc()]), "https://youtu.be/a")
    jid = make_job("https://youtu.be/b", [oc()])
    iid = library.add_to_library(binh.id, "https://youtu.be/b", jid)
    shared.sync_job(jid, resurrect=True)
    library.set_note(binh.id, iid, "ghi chú bí mật")
    assert "bí mật" not in str(shared.list_places(an.id))


# ---------- xoá tài khoản, xuất dữ liệu ----------
def test_export_and_delete_cover_social_data(client, people):
    an, binh, chi = people
    make_friends(an, binh)
    social.block(an.id, chi.id)
    social.report_user(an.id, chi.id, "spam", None)
    code = social.get_invite(an.id)
    social.set_default_visibility(an.id, "private")
    a = as_user("anh")
    data = a.get("/me/export").json()
    assert data["social"] == {"friends": [{"username": "binh", "since": data["social"]["friends"][0]["since"]}],
                              "blocked": ["chi"], "default_visibility": "private"}
    assert a.request("DELETE", "/me/account", json={"password": PW}).status_code == 204
    with db.connect() as conn:
        for sql in ("SELECT COUNT(*) FROM friendships", "SELECT COUNT(*) FROM blocks",
                    "SELECT COUNT(*) FROM user_reports", "SELECT COUNT(*) FROM invite_links",
                    "SELECT COUNT(*) FROM user_settings", "SELECT COUNT(*) FROM friend_requests"):
            assert conn.execute(sql).fetchone()[0] == 0, sql
    assert TestClient(api.app).get(f"/invite/{code}").status_code == 404
    assert social.list_friends(binh.id) == []


def test_requires_login(client):
    anon = TestClient(api.app)
    for method, path in (("get", "/me/friends"), ("get", "/me/invite"), ("get", "/me/blocks"),
                         ("get", "/me/privacy"), ("get", "/me/friends/summary")):
        assert getattr(anon, method)(path).status_code == 401, path
