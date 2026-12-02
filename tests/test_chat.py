import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app import api
from app.accounts import users
from app.chat import realtime, router as chat_router, service as chat
from app.core import db, ratelimit
from app.extraction import jobs, pipeline
from app.extraction.schema import Extraction, Place
from app.places import library, shared
from app.social import service as social

PW = "matkhau-day-du-123"


def oc(name="Ốc Oanh", addr="534 Vĩnh Khánh, Quận 4"):
    return Place(name=name, address=addr, district="Quận 4", category="quán ăn", review="Ốc tươi",
                 confidence=0.93, timestamps=["00:12"], evidence=["onscreen"])


def save(user_id, url, places):
    jid = jobs.create_job(url)
    jobs.update_job(jid, "done", result=Extraction(places=places, title="Video", thumbnail="t.jpg",
                                                  transcript="LỜI NÓI NỘI BỘ"))
    iid = library.add_to_library(user_id, url, jid)
    shared.sync_job(jid, resurrect=True)
    return iid


def make_friends(a, b):
    social.send_request(a.id, b.username)
    social.accept_request(b.id, social.list_requests(b.id)["incoming"][0]["id"])


@pytest.fixture
def people():
    ratelimit._hits.clear()
    return [users.create_user(n, PW, n.capitalize()) for n in ("anh", "binh", "chi", "dung")]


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


@pytest.fixture
def friends(people):
    """anh là bạn của binh, chi, dung."""
    an, binh, chi, dung = people
    for o in (binh, chi, dung):
        make_friends(an, o)
    return people


@pytest.fixture
def group(client, friends):
    """Nhóm 'Ăn trưa' do anh tạo, có binh và chi."""
    a = as_user("anh")
    g = a.post("/me/chats/groups", json={"name": "Ăn trưa", "member_ids": [friends[1].id, friends[2].id]})
    assert g.status_code == 201
    return a, g.json()["id"]


# ---------- 1-1 ----------
def test_direct_requires_friends_and_is_unique(client, people):
    an, binh, chi, _ = people
    a = as_user("anh")
    assert a.post("/me/chats/direct", json={"friend_id": binh.id}).status_code == 403   # chưa là bạn
    make_friends(an, binh)
    c1 = a.post("/me/chats/direct", json={"friend_id": binh.id}).json()
    c2 = as_user("binh").post("/me/chats/direct", json={"friend_id": an.id}).json()
    assert c1["id"] == c2["id"] and c1["kind"] == "direct"                              # mỗi cặp một cuộc trò chuyện
    assert c1["name"] == "Binh" and c2["name"] == "Anh"                                 # tên là của người kia
    assert a.post("/me/chats/direct", json={"friend_id": an.id}).status_code == 400
    assert a.post("/me/chats/direct", json={"friend_id": 9999}).status_code == 404


def test_direct_blocked_is_not_found(client, people):
    an, binh, *_ = people
    make_friends(an, binh)
    social.block(binh.id, an.id)
    assert as_user("anh").post("/me/chats/direct", json={"friend_id": binh.id}).status_code == 404


def test_send_receive_unread_and_read(client, friends):
    an, binh, *_ = friends
    a, b = as_user("anh"), as_user("binh")
    cid = a.post("/me/chats/direct", json={"friend_id": binh.id}).json()["id"]
    assert a.post(f"/me/chats/{cid}/messages", json={"text": "  trưa nay ăn gì?  "}).status_code == 201
    a.post(f"/me/chats/{cid}/messages", json={"text": "ốc nhé"})
    convs = b.get("/me/chats").json()
    assert convs[0]["unread"] == 2 and convs[0]["last_message"]["text"] == "ốc nhé"
    assert convs[0]["last_message"]["sender"]["username"] == "anh"
    assert a.get("/me/chats").json()[0]["unread"] == 0                                 # tin của mình không tính chưa đọc
    assert b.get("/me/chats/summary").json() == {"unread": 2}
    msgs = b.get(f"/me/chats/{cid}/messages").json()["messages"]
    assert [m["text"] for m in msgs] == ["trưa nay ăn gì?", "ốc nhé"]
    assert b.post(f"/me/chats/{cid}/read", json={"message_id": msgs[-1]["id"]}).status_code == 204
    assert b.get("/me/chats/summary").json() == {"unread": 0}
    assert b.post(f"/me/chats/{cid}/read", json={"message_id": 1}).status_code == 204  # không được "đọc lùi"
    assert b.get("/me/chats/summary").json() == {"unread": 0}


def test_unverified_signup_user_cannot_chat(client, friends):
    new = users.create_user("moi_dky", PW, email="moi@example.com", source="signup")
    make_friends(friends[0], new)
    m = as_user("moi_dky")
    assert m.post("/me/chats/direct", json={"friend_id": friends[0].id}).status_code == 403
    assert m.post("/me/chats/groups", json={"name": "x"}).status_code == 403
    users.mark_email_verified(new.id)
    assert m.post("/me/chats/direct", json={"friend_id": friends[0].id}).status_code == 200


def test_unfriended_cannot_send_but_history_stays(client, friends):
    an, binh, *_ = friends
    a = as_user("anh")
    cid = a.post("/me/chats/direct", json={"friend_id": binh.id}).json()["id"]
    a.post(f"/me/chats/{cid}/messages", json={"text": "chào"})
    social.remove_friend(an.id, binh.id)
    assert a.post(f"/me/chats/{cid}/messages", json={"text": "còn đó không"}).status_code == 403
    assert [m["text"] for m in a.get(f"/me/chats/{cid}/messages").json()["messages"]] == ["chào"]
    social.block(binh.id, an.id)
    assert as_user("binh").post(f"/me/chats/{cid}/messages", json={"text": "x"}).status_code == 403


def test_message_validation_and_non_members(client, friends):
    an, binh, chi, _ = friends
    a = as_user("anh")
    cid = a.post("/me/chats/direct", json={"friend_id": binh.id}).json()["id"]
    assert a.post(f"/me/chats/{cid}/messages", json={"text": "   "}).status_code == 400
    assert a.post(f"/me/chats/{cid}/messages", json={"text": "x" * (chat.MAX_TEXT + 1)}).status_code == 400
    assert a.post(f"/me/chats/{cid}/messages", json={}).status_code == 400
    assert a.post(f"/me/chats/{cid}/messages", json={"text": "a", "place_id": 1}).status_code == 400
    outsider = as_user("chi")
    for method, path in (("get", f"/me/chats/{cid}"), ("get", f"/me/chats/{cid}/messages")):
        assert getattr(outsider, method)(path).status_code == 404
    assert outsider.post(f"/me/chats/{cid}/messages", json={"text": "chen vào"}).status_code == 404


def test_send_rate_limit(client, friends):
    a = as_user("anh")
    cid = a.post("/me/chats/direct", json={"friend_id": friends[1].id}).json()["id"]
    codes = [a.post(f"/me/chats/{cid}/messages", json={"text": f"m{i}"}).status_code for i in range(22)]
    assert codes[:20] == [201] * 20 and codes[20] == 429


def test_pagination(client, friends):
    a = as_user("anh")
    cid = a.post("/me/chats/direct", json={"friend_id": friends[1].id}).json()["id"]
    for i in range(7):
        chat.send_text(friends[0].id, cid, f"tin {i}")
    page = a.get(f"/me/chats/{cid}/messages", params={"limit": 3}).json()
    assert [m["text"] for m in page["messages"]] == ["tin 4", "tin 5", "tin 6"] and page["has_more"] is True
    older = a.get(f"/me/chats/{cid}/messages", params={"limit": 3, "before": page["messages"][0]["id"]}).json()
    assert [m["text"] for m in older["messages"]] == ["tin 1", "tin 2", "tin 3"] and older["has_more"] is True
    oldest = a.get(f"/me/chats/{cid}/messages", params={"limit": 3, "before": older["messages"][0]["id"]}).json()
    assert [m["text"] for m in oldest["messages"]] == ["tin 0"] and oldest["has_more"] is False
    newer = a.get(f"/me/chats/{cid}/messages", params={"after": page["messages"][0]["id"]}).json()
    assert [m["text"] for m in newer["messages"]] == ["tin 5", "tin 6"]


# ---------- nhóm ----------
def test_create_group(client, friends):
    an, binh, chi, dung = friends
    a = as_user("anh")
    assert a.post("/me/chats/groups", json={"name": ""}).status_code == 422
    assert a.post("/me/chats/groups", json={"name": "   "}).status_code == 400
    non_friend = users.create_user("la_nguoi", PW)
    assert a.post("/me/chats/groups", json={"name": "x", "member_ids": [non_friend.id]}).status_code == 403
    g = a.post("/me/chats/groups", json={"name": "  Ăn trưa  ", "member_ids": [binh.id, chi.id, binh.id, an.id]}).json()
    assert g["name"] == "Ăn trưa" and g["role"] == "owner" and g["join_token"] is None
    assert sorted(m["username"] for m in g["members"]) == ["anh", "binh", "chi"]
    assert {m["username"]: m["role"] for m in g["members"]}["anh"] == "owner"
    first = a.get(f"/me/chats/{g['id']}/messages").json()["messages"][0]
    assert first["kind"] == "system" and "tạo nhóm" in first["text"] and first["sender"] is None
    b = as_user("binh").get("/me/chats").json()[0]
    assert b["name"] == "Ăn trưa" and b["role"] == "member" and b["join_token"] is None  # chỉ chủ nhóm thấy token


def test_group_limits(client, friends, monkeypatch):
    monkeypatch.setattr(chat, "MAX_MEMBERS", 3)
    a = as_user("anh")
    ids = [p.id for p in friends[1:]]
    assert a.post("/me/chats/groups", json={"name": "đông", "member_ids": ids}).status_code == 409   # 4 > 3
    monkeypatch.setattr(chat, "MAX_GROUPS", 1)
    assert a.post("/me/chats/groups", json={"name": "g1", "member_ids": ids[:1]}).status_code == 201
    assert a.post("/me/chats/groups", json={"name": "g2", "member_ids": ids[:1]}).status_code == 409


def test_any_member_adds_their_friends(group, friends):
    a, gid = group
    an, binh, chi, dung = friends
    make_friends(binh, dung)                                           # dung là bạn của binh, không phải của chi
    b, c = as_user("binh"), as_user("chi")
    assert c.post(f"/me/chats/{gid}/members", json={"user_ids": [dung.id]}).status_code == 403   # chi không có bạn dung
    r = b.post(f"/me/chats/{gid}/members", json={"user_ids": [dung.id, binh.id]})
    assert r.status_code == 200 and "dung" in [m["username"] for m in r.json()["members"]]
    assert as_user("dung").get(f"/me/chats/{gid}").status_code == 200
    again = b.post(f"/me/chats/{gid}/members", json={"user_ids": [dung.id]}).json()
    assert len(again["members"]) == 4                                  # thêm lại không nhân đôi
    assert as_user("dung").post(f"/me/chats/{gid}/messages", json={"text": "chào cả nhà"}).status_code == 201
    stranger = users.create_user("nguoila", PW)
    assert as_user("nguoila").post(f"/me/chats/{gid}/members", json={"user_ids": [dung.id]}).status_code == 404
    assert stranger.id


def test_member_limit_on_add(group, friends, monkeypatch):
    a, gid = group
    monkeypatch.setattr(chat, "MAX_MEMBERS", 3)
    assert a.post(f"/me/chats/{gid}/members", json={"user_ids": [friends[3].id]}).status_code == 409


def test_owner_removes_rename_and_leave(group, friends):
    a, gid = group
    an, binh, chi, dung = friends
    b = as_user("binh")
    assert b.delete(f"/me/chats/{gid}/members/{chi.id}").status_code == 403          # chỉ chủ nhóm
    assert b.patch(f"/me/chats/{gid}", json={"name": "đổi"}).status_code == 403
    assert a.patch(f"/me/chats/{gid}", json={"name": "Ăn tối"}).json()["name"] == "Ăn tối"
    assert a.delete(f"/me/chats/{gid}/members/{an.id}").status_code == 400
    assert a.delete(f"/me/chats/{gid}/members/{dung.id}").status_code == 404
    assert a.delete(f"/me/chats/{gid}/members/{chi.id}").status_code == 204
    assert as_user("chi").get(f"/me/chats/{gid}").status_code == 404                  # bị mời ra thì như không tồn tại
    assert b.post(f"/me/chats/{gid}/leave").status_code == 204
    # chủ nhóm là người cuối cùng rời: nhóm đóng
    assert a.post(f"/me/chats/{gid}/leave").status_code == 204
    assert a.get(f"/me/chats/{gid}").status_code == 404 and a.get("/me/chats").json() == []


def test_owner_leaving_promotes_longest_member(group, friends):
    a, gid = group
    a.post(f"/me/chats/{gid}/leave")
    g = as_user("binh").get(f"/me/chats/{gid}").json()
    roles = {m["username"]: m["role"] for m in g["members"]}
    assert roles == {"binh": "owner", "chi": "member"}                              # binh vào trước chi
    assert g["join_token"] is None
    assert as_user("binh").post(f"/me/chats/{gid}/join-link", json={"enabled": True}).json()["join_token"]


def test_direct_cannot_be_left_or_managed(client, friends):
    a = as_user("anh")
    cid = a.post("/me/chats/direct", json={"friend_id": friends[1].id}).json()["id"]
    assert a.post(f"/me/chats/{cid}/leave").status_code == 400
    assert a.patch(f"/me/chats/{cid}", json={"name": "x"}).status_code == 400
    assert a.post(f"/me/chats/{cid}/members", json={"user_ids": [friends[2].id]}).status_code == 400


def test_join_link_flow(group, friends):
    a, gid = group
    an, binh, chi, dung = friends
    anon, d = TestClient(api.app), as_user("dung")
    assert as_user("binh").post(f"/me/chats/{gid}/join-link", json={"enabled": True}).status_code == 403
    token = a.post(f"/me/chats/{gid}/join-link", json={"enabled": True}).json()["join_token"]
    assert len(token) >= 20 and a.post(f"/me/chats/{gid}/join-link", json={"enabled": True}).json()["join_token"] == token
    assert a.get(f"/me/chats/{gid}").json()["join_token"] == token
    assert anon.get(f"/join/{token}").json() == {"name": "Ăn trưa", "members": 3, "full": False}   # công khai, tối thiểu
    assert anon.get("/join/khong-ton-tai-token-1").status_code == 404
    # người chưa là bạn của ai cũng vào được, nhưng KHÔNG tự thành bạn và không mở thư viện
    stranger = users.create_user("nguoila", PW)
    s = as_user("nguoila")
    assert s.post("/me/chats/join", json={"code": token}).json()["id"] == gid
    assert not social.are_friends(stranger.id, an.id) and not social.are_friends(stranger.id, binh.id)
    assert s.get("/me/friends").json()["friends"] == []
    assert s.post("/me/chats/join", json={"code": token}).status_code == 200            # vào lại: không lỗi, không nhân đôi
    assert len(a.get(f"/me/chats/{gid}").json()["members"]) == 4
    assert s.post(f"/me/chats/{gid}/messages", json={"text": "xin chào"}).status_code == 201
    # đổi link: link cũ chết; tắt: chết
    new = a.post(f"/me/chats/{gid}/join-link", json={"regenerate": True}).json()["join_token"]
    assert new != token and d.post("/me/chats/join", json={"code": token}).status_code == 404
    assert a.post(f"/me/chats/{gid}/join-link", json={"enabled": False}).json()["join_token"] is None
    assert d.post("/me/chats/join", json={"code": new}).status_code == 404
    assert anon.get(f"/join/{new}").status_code == 404


def test_join_link_full_group_and_group_limit(group, friends, monkeypatch):
    a, gid = group
    token = a.post(f"/me/chats/{gid}/join-link", json={"enabled": True}).json()["join_token"]
    monkeypatch.setattr(chat, "MAX_MEMBERS", 3)
    assert TestClient(api.app).get(f"/join/{token}").json()["full"] is True
    assert as_user("dung").post("/me/chats/join", json={"code": token}).status_code == 409


def test_join_page_open_graph_is_escaped(client, friends):
    a = as_user("anh")
    gid = a.post("/me/chats/groups", json={"name": 'Nhóm <script>alert("x")</script> & "ốc"'}).json()["id"]
    token = a.post(f"/me/chats/{gid}/join-link", json={"enabled": True}).json()["join_token"]
    r = TestClient(api.app).get(f"/g/{token}")
    assert r.status_code == 200 and "og:title" in r.text and "1 thành viên" in r.text
    assert "<script>alert" not in r.text and "&lt;script&gt;" in r.text
    assert TestClient(api.app).get("/g/khong-ton-tai-token-1").status_code == 404


# ---------- xoá tin, thẻ quán ----------
def test_delete_message_permissions(group, friends):
    a, gid = group
    b, c = as_user("binh"), as_user("chi")
    mid = b.post(f"/me/chats/{gid}/messages", json={"text": "tin của binh"}).json()["id"]
    assert c.delete(f"/me/chats/{gid}/messages/{mid}").status_code == 403             # thành viên không xoá tin người khác
    assert a.delete(f"/me/chats/{gid}/messages/{mid}").status_code == 204             # chủ nhóm xoá được
    gone = [m for m in c.get(f"/me/chats/{gid}/messages").json()["messages"] if m["id"] == mid][0]
    assert gone["deleted"] is True and gone["text"] is None and gone["card"] is None
    assert a.delete(f"/me/chats/{gid}/messages/{mid}").status_code == 404
    own = c.post(f"/me/chats/{gid}/messages", json={"text": "tin của chi"}).json()["id"]
    assert c.delete(f"/me/chats/{gid}/messages/{own}").status_code == 204
    system_id = a.get(f"/me/chats/{gid}/messages").json()["messages"][0]["id"]
    assert a.delete(f"/me/chats/{gid}/messages/{system_id}").status_code == 404       # tin hệ thống không xoá được


def test_direct_has_no_owner_power(client, friends):
    a, b = as_user("anh"), as_user("binh")
    cid = a.post("/me/chats/direct", json={"friend_id": friends[1].id}).json()["id"]
    mid = b.post(f"/me/chats/{cid}/messages", json={"text": "của binh"}).json()["id"]
    assert a.delete(f"/me/chats/{cid}/messages/{mid}").status_code == 403


def test_place_card_snapshot_and_privacy(group, friends):
    a, gid = group
    an, binh, chi, _ = friends
    iid = save(an.id, "https://youtu.be/v01", [oc()])
    library.set_note(an.id, iid, "ghi chú bí mật")
    pid = a.get("/me/places").json()[0]["id"]
    a.put(f"/me/places/{pid}/rating", json={"stars": 5, "comment": "nhận xét của anh"})
    r = a.post(f"/me/chats/{gid}/messages", json={"place_id": pid})
    assert r.status_code == 201 and r.json()["kind"] == "place"
    card = r.json()["card"]
    assert card["place"]["name"] == "Ốc Oanh" and "stars" not in card and "ref" not in card   # mặc định không kèm sao
    body = as_user("binh").get(f"/me/chats/{gid}/messages").text
    for secret in ("bí mật", "nhận xét của anh", "LỜI NÓI NỘI BỘ", "0.93", "onscreen", "00:12"):
        assert secret not in body, secret
    with_rating = a.post(f"/me/chats/{gid}/messages", json={"place_id": pid, "with_rating": True}).json()["card"]
    assert with_rating["stars"] == 5 and with_rating["comment"] == "nhận xét của anh"
    # bản chụp: người gửi bỏ lưu quán thì thẻ vẫn còn
    a.delete(f"/me/places/{pid}")
    kinds = [m for m in as_user("chi").get(f"/me/chats/{gid}/messages").json()["messages"] if m["kind"] == "place"]
    assert len(kinds) == 2 and kinds[0]["card"]["place"]["name"] == "Ốc Oanh"


def test_place_card_requires_address_and_ownership(group, friends):
    a, gid = group
    an, binh, *_ = friends
    save(an.id, "https://youtu.be/v02", [Place(name="Quán Không Địa Chỉ", confidence=0.9)])
    pid = a.get("/me/places").json()[0]["id"]
    assert a.post(f"/me/chats/{gid}/messages", json={"place_id": pid}).status_code == 409
    save(binh.id, "https://youtu.be/v03", [oc("Quán Của Binh", "9 Lê Lợi, Quận 1")])
    bid = shared.list_places(binh.id)[0]["id"]
    assert a.post(f"/me/chats/{gid}/messages", json={"place_id": bid}).status_code == 409   # không phải quán của mình
    assert a.post(f"/me/chats/{gid}/messages", json={"place_id": 99999}).status_code == 409


def test_save_card_to_library(group, friends):
    a, gid = group
    an, binh, chi, _ = friends
    save(an.id, "https://youtu.be/v01", [oc()])
    pid = a.get("/me/places").json()[0]["id"]
    mid = a.post(f"/me/chats/{gid}/messages", json={"place_id": pid, "with_rating": True}).json()["id"]
    b = as_user("binh")
    assert b.post(f"/me/chats/{gid}/messages/{mid}/save").json() == {"outcome": "saved"}
    mine = b.get("/me/places").json()
    assert [p["place"]["name"] for p in mine] == ["Ốc Oanh"] and mine[0]["stars"] is None   # không sao chép sao
    assert mine[0]["saved_from"]["username"] == "anh" and mine[0]["sources"][0]["item_id"] is None
    assert b.post(f"/me/chats/{gid}/messages/{mid}/save").json() == {"outcome": "already"}
    # người ngoài nhóm không lưu được; thẻ đã xoá không lưu được
    assert as_user("dung").post(f"/me/chats/{gid}/messages/{mid}/save").status_code == 404
    a.delete(f"/me/chats/{gid}/messages/{mid}")
    assert as_user("chi").post(f"/me/chats/{gid}/messages/{mid}/save").status_code == 404
    text_id = a.post(f"/me/chats/{gid}/messages", json={"text": "chữ"}).json()["id"]
    assert b.post(f"/me/chats/{gid}/messages/{text_id}/save").status_code == 404


# ---------- danh sách quán của nhóm ----------
def put_place(user, session, cid, name, addr="12 Nguyễn Huệ, Quận 1"):
    """`user` lưu một quán rồi gửi thẻ quán vào cuộc trò chuyện. Trả id tin (= ref của thẻ)."""
    save(user.id, f"https://youtu.be/{name.encode().hex()}", [oc(name, addr)])
    pid = next(p["id"] for p in session.get("/me/places").json() if p["place"]["name"] == name)
    r = session.post(f"/me/chats/{cid}/messages", json={"place_id": pid})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def listed(session, cid):
    return [p["card"]["place"]["name"] for p in session.get(f"/me/chats/{cid}/places").json()]


def test_remove_place_then_resend_shows_again(group, friends, monkeypatch):
    a, gid = group
    an, binh, *_ = friends
    r_oc = put_place(an, a, gid, "Ốc Oanh")
    put_place(an, a, gid, "Phở Hòa")
    first = a.get(f"/me/chats/{gid}/places").json()
    assert listed(a, gid) == ["Phở Hòa", "Ốc Oanh"] and first[0]["sent_at"] and first[0]["sent_by"] == "Anh"
    events = []
    monkeypatch.setattr(realtime.broker, "publish", lambda ids, ev: events.append((sorted(ids), ev)))
    b = as_user("binh")
    r = b.delete(f"/me/chats/{gid}/places/{r_oc}")                       # thành viên thường cũng gỡ được
    assert r.status_code == 200
    assert listed(a, gid) == ["Phở Hòa"] and listed(b, gid) == ["Phở Hòa"]
    # tin nhắn thẻ vẫn còn trong cuộc trò chuyện; có tin hệ thống thông báo
    msgs = a.get(f"/me/chats/{gid}/messages").json()["messages"]
    assert sum(m["kind"] == "place" for m in msgs) == 2
    assert msgs[-1]["kind"] == "system" and msgs[-1]["text"] == "Binh đã gỡ Ốc Oanh khỏi danh sách quán"
    # realtime: tin hệ thống + sự kiện cập nhật danh sách, tới cả nhóm
    members = sorted(m["id"] for m in a.get(f"/me/chats/{gid}").json()["members"])
    upd = [ev for _, ev in events if ev["type"] == "places_updated"]
    assert upd == [{"type": "places_updated", "conversation_id": gid, "removed_ref": r_oc}]
    assert [ids for ids, ev in events if ev["type"] == "places_updated"] == [members]
    assert any(ev["type"] == "message" and ev["message"]["kind"] == "system" for _, ev in events)
    # gỡ lần nữa / ref không có trong danh sách → 404
    assert b.delete(f"/me/chats/{gid}/places/{r_oc}").status_code == 404
    assert b.delete(f"/me/chats/{gid}/places/999999").status_code == 404
    # gửi lại thẻ → quán hiện lại (thẻ mới có id lớn hơn mốc gỡ)
    put_place(an, a, gid, "Ốc Oanh")
    assert listed(a, gid) == ["Ốc Oanh", "Phở Hòa"]
    # gỡ lần nữa gỡ cả thẻ cũ lẫn thẻ gửi lại
    new_ref = a.get(f"/me/chats/{gid}/places").json()[0]["ref"]
    assert a.delete(f"/me/chats/{gid}/places/{new_ref}").status_code == 200
    assert listed(a, gid) == ["Phở Hòa"]


def test_remove_place_permissions_and_direct_chat(client, group, friends):
    a, gid = group
    an, binh, *_ = friends
    ref = put_place(an, a, gid, "Ốc Oanh")
    assert as_user("dung").delete(f"/me/chats/{gid}/places/{ref}").status_code == 404   # người ngoài nhóm
    assert listed(a, gid) == ["Ốc Oanh"]
    assert TestClient(api.app).delete(f"/me/chats/{gid}/places/{ref}").status_code == 401
    direct = a.post("/me/chats/direct", json={"friend_id": binh.id}).json()["id"]
    dref = put_place(an, a, direct, "Quán 1-1")
    assert a.delete(f"/me/chats/{direct}/places/{dref}").status_code == 400            # chat 1-1 không có danh sách
    assert listed(a, direct) == ["Quán 1-1"]
    assert a.delete(f"/me/chats/{direct}/places/{ref}").status_code == 400
    assert a.delete(f"/me/chats/{gid}/places/{dref}").status_code == 404                # thẻ của cuộc khác


def test_removed_place_leaves_polls_and_bot_alone(group, friends):
    a, gid = group
    an, *_ = friends
    refs = [put_place(an, a, gid, n) for n in ("Ốc Oanh", "Phở Hòa", "Bún Bò")]
    poll = a.post(f"/me/chats/{gid}/polls", json={"question": "Ăn đâu?", "refs": refs[:2]})
    assert poll.status_code == 201
    assert a.delete(f"/me/chats/{gid}/places/{refs[0]}").status_code == 200
    # bình chọn đang mở giữ nguyên bản chụp thẻ
    open_poll = a.get(f"/me/chats/{gid}/polls").json()[0]
    assert [o["card"]["place"]["name"] for o in open_poll["options"]] == ["Ốc Oanh", "Phở Hòa"] and open_poll["status"] == "open"
    assert a.put(f"/me/chats/{gid}/polls/{open_poll['id']}/vote", json={"option_index": 0}).status_code == 200
    # bình chọn mới không chọn được quán đã gỡ
    bad = a.post(f"/me/chats/{gid}/polls", json={"question": "Lại ăn đâu?", "refs": [refs[0], refs[1]]})
    assert bad.status_code == 400
    ok = a.post(f"/me/chats/{gid}/polls", json={"question": "Lại ăn đâu?", "refs": refs[1:]})
    assert ok.status_code == 201
    # MealMeal AI không thấy quán đã gỡ, nhưng thấy lại khi quán được gửi lại
    assert [c["place"]["name"] for c in chat.bot_context(an.id, gid)["places"]] == ["Bún Bò", "Phở Hòa"]
    put_place(an, a, gid, "Ốc Oanh")
    assert [c["place"]["name"] for c in chat.bot_context(an.id, gid)["places"]] == ["Ốc Oanh", "Bún Bò", "Phở Hòa"]


def test_removed_place_without_shared_id_is_keyed_by_message(group, friends):
    a, gid = group
    an, *_ = friends
    ref = put_place(an, a, gid, "Ốc Oanh")
    with db._lock, db.connect() as conn:       # thẻ cũ không có shared_place_id
        p = json.loads(conn.execute("SELECT payload FROM messages WHERE id=?", (ref,)).fetchone()["payload"])
        p.pop("shared_place_id", None)
        conn.execute("UPDATE messages SET payload=? WHERE id=?", (json.dumps(p), ref))
    ref2 = put_place(an, a, gid, "Ốc Oanh")    # cùng quán, thẻ mới (có shared_place_id)
    assert a.delete(f"/me/chats/{gid}/places/{ref}").status_code == 200
    assert listed(a, gid) == ["Ốc Oanh"]       # chỉ thẻ không có id bị gỡ, thẻ kia vẫn hiện
    assert a.get(f"/me/chats/{gid}/places").json()[0]["ref"] == ref2


def test_blocked_sender_places_stay_hidden_after_removal(group, friends):
    a, gid = group
    an, binh, chi, _ = friends
    b, c = as_user("binh"), as_user("chi")
    r_b = put_place(binh, b, gid, "Quán Của Binh")
    r_c = put_place(chi, c, gid, "Quán Của Chi")
    social.block(an.id, binh.id)
    assert listed(a, gid) == ["Quán Của Chi"] and listed(c, gid) == ["Quán Của Chi", "Quán Của Binh"]
    assert a.delete(f"/me/chats/{gid}/places/{r_b}").status_code == 404      # anh không thấy quán của người bị chặn
    assert a.delete(f"/me/chats/{gid}/places/{r_c}").status_code == 200
    assert listed(a, gid) == [] and listed(c, gid) == ["Quán Của Binh"]
    assert [x["place"]["name"] for x in chat.bot_context(an.id, gid)["places"]] == []


# ---------- chặn ----------
def test_blocked_sender_hidden_everywhere(group, friends):
    a, gid = group
    an, binh, chi, _ = friends
    b, c = as_user("binh"), as_user("chi")
    b.post(f"/me/chats/{gid}/messages", json={"text": "tin từ người bị chặn"})
    c.post(f"/me/chats/{gid}/messages", json={"text": "tin từ chi"})
    assert a.get("/me/chats/summary").json()["unread"] == 2
    social.block(an.id, binh.id)                                       # anh chặn binh (và huỷ kết bạn)
    texts = [m["text"] for m in a.get(f"/me/chats/{gid}/messages").json()["messages"] if m["kind"] == "text"]
    assert texts == ["tin từ chi"]
    assert a.get("/me/chats/summary").json()["unread"] == 1             # không đếm tin người bị chặn
    assert a.get("/me/chats").json()[0]["last_message"]["text"] == "tin từ chi"
    # chi vẫn thấy cả hai; binh không biết mình bị chặn
    assert [m["text"] for m in c.get(f"/me/chats/{gid}/messages").json()["messages"] if m["kind"] == "text"] == [
        "tin từ người bị chặn", "tin từ chi"]
    assert b.post(f"/me/chats/{gid}/messages", json={"text": "vẫn gửi được"}).status_code == 201
    assert "vẫn gửi được" not in a.get(f"/me/chats/{gid}/messages").text
    assert all("người bị chặn" not in json.dumps(e) for e in chat.messages_after(an.id, 0))


# ---------- báo cáo tin nhắn ----------
def test_report_message_flow(group, friends):
    a, gid = group
    an, binh, chi, _ = friends
    users.create_user("quantri", "admin-matkhau-123", is_admin=True)
    b, c = as_user("binh"), as_user("chi")
    b.post(f"/me/chats/{gid}/messages", json={"text": "mở đầu"})
    mid = b.post(f"/me/chats/{gid}/messages", json={"text": "tin xấu"}).json()["id"]
    assert b.post(f"/me/chats/{gid}/messages/{mid}/report", json={"reason": "spam"}).status_code == 400  # tin của mình
    assert c.post(f"/me/chats/{gid}/messages/{mid}/report", json={"reason": "bậy"}).status_code == 400
    assert as_user("dung").post(f"/me/chats/{gid}/messages/{mid}/report", json={"reason": "spam"}).status_code == 404
    assert c.post(f"/me/chats/{gid}/messages/{mid}/report", json={"reason": "quay_roi", "detail": "làm phiền"}).status_code == 201
    system_id = a.get(f"/me/chats/{gid}/messages").json()["messages"][0]["id"]
    assert c.post(f"/me/chats/{gid}/messages/{system_id}/report", json={"reason": "spam"}).status_code == 404
    # chủ nhóm thấy báo cáo trong nhóm của mình và xử lý được; thành viên thì không
    assert c.get(f"/me/chats/{gid}/reports").status_code == 403
    owner = a.get(f"/me/chats/{gid}/reports").json()
    assert len(owner) == 1 and owner[0]["reported"]["username"] == "binh" and owner[0]["reason"] == "quay_roi"
    assert [x["text"] for x in owner[0]["context"]][-2:] == ["mở đầu", "tin xấu"]        # kèm ngữ cảnh lúc báo cáo
    # admin hệ thống cũng thấy
    adm = TestClient(api.app)
    adm.post("/auth/login", json={"username": "quantri", "password": "admin-matkhau-123"})
    assert as_user("anh").get("/admin/message-reports").status_code == 403
    rep = adm.get("/admin/message-reports").json()
    assert rep[0]["conversation"] == "Ăn trưa" and rep[0]["reporter"]["username"] == "chi"
    assert adm.get("/admin/overview").json()["open_message_reports"] == 1
    assert adm.post(f"/admin/message-reports/{rep[0]['id']}/resolve").status_code == 204
    assert adm.post(f"/admin/message-reports/{rep[0]['id']}/resolve").status_code == 404
    assert adm.get("/admin/message-reports").json() == [] and a.get(f"/me/chats/{gid}/reports").json() == []
    # chủ nhóm xử lý một báo cáo khác
    c.post(f"/me/chats/{gid}/messages/{mid}/report", json={"reason": "spam"})
    rid = a.get(f"/me/chats/{gid}/reports").json()[0]["id"]
    assert b.post(f"/me/chats/{gid}/reports/{rid}/resolve").status_code == 403
    assert a.post(f"/me/chats/{gid}/reports/{rid}/resolve").status_code == 204


# ---------- xoá tài khoản, xuất dữ liệu ----------
def test_account_deletion_anonymises_messages(group, friends):
    a, gid = group
    an, binh, chi, _ = friends
    b = as_user("binh")
    b.post(f"/me/chats/{gid}/messages", json={"text": "tin của binh"})
    data = b.get("/me/export").json()
    assert data["chat"]["messages_sent"][0]["text"] == "tin của binh"
    assert [c["name"] for c in data["chat"]["conversations"]] == ["Ăn trưa"]
    assert b.request("DELETE", "/me/account", json={"password": PW}).status_code == 204
    msgs = a.get(f"/me/chats/{gid}/messages").json()["messages"]
    gone = [m for m in msgs if m["text"] == "tin của binh"][0]
    assert gone["sender"]["display_name"] == "Người dùng đã xoá tài khoản" and gone["sender"]["username"] is None
    assert [m["username"] for m in a.get(f"/me/chats/{gid}").json()["members"]] == ["anh", "chi"]


def test_account_deletion_can_erase_message_content(group, friends):
    a, gid = group
    b = as_user("binh")
    b.post(f"/me/chats/{gid}/messages", json={"text": "nội dung riêng"})
    assert b.request("DELETE", "/me/account", json={"password": PW, "delete_messages": True}).status_code == 204
    body = a.get(f"/me/chats/{gid}/messages").text
    assert "nội dung riêng" not in body
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM messages WHERE body='nội dung riêng'").fetchone()[0] == 0


def test_account_deletion_hands_over_ownership(group, friends):
    a, gid = group
    assert a.request("DELETE", "/me/account", json={"password": PW}).status_code == 204
    g = as_user("binh").get(f"/me/chats/{gid}").json()
    assert {m["username"]: m["role"] for m in g["members"]} == {"binh": "owner", "chi": "member"}


def test_direct_survives_deletion_of_other_party(client, friends):
    an, binh, *_ = friends
    a = as_user("anh")
    cid = a.post("/me/chats/direct", json={"friend_id": binh.id}).json()["id"]
    chat.send_text(binh.id, cid, "tạm biệt")
    as_user("binh").request("DELETE", "/me/account", json={"password": PW})
    msgs = a.get(f"/me/chats/{cid}/messages").json()["messages"]
    assert msgs[0]["text"] == "tạm biệt" and msgs[0]["sender"]["display_name"] == "Người dùng đã xoá tài khoản"


# ---------- thời gian thực ----------
def run(coro):
    return asyncio.run(coro)


async def take(gen, n, timeout=3):
    out = []
    while len(out) < n:
        out.append(await asyncio.wait_for(gen.__anext__(), timeout))
    return out


def parse(chunk):
    """'id: 1\\nevent: message\\ndata: {...}\\n\\n' → (id, event, data)"""
    fields = dict(line.split(": ", 1) for line in chunk.strip().split("\n") if ": " in line)
    return fields.get("id"), fields.get("event"), json.loads(fields["data"]) if "data" in fields else None


async def never():
    return False


def test_sse_delivers_new_messages_and_loses_nothing(group, friends):
    a, gid = group
    an, binh, chi, dung = friends

    async def scenario():
        gen = chat_router.event_stream(binh.id, None, never, heartbeat=0.2)
        assert (await take(gen, 2)) == ["retry: 3000\n\n", chat_router._sse({"type": "ready"})]
        assert realtime.broker.connections(binh.id) == 1
        await asyncio.to_thread(chat.send_text, an.id, gid, "tin realtime")
        await asyncio.to_thread(chat.send_text, chi.id, gid, "tin thứ hai")
        got = [parse(x) for x in await take(gen, 2)]
        assert [(g[1], g[2]["message"]["text"]) for g in got] == [("message", "tin realtime"), ("message", "tin thứ hai")]
        assert int(got[0][0]) < int(got[1][0]) and got[0][2]["conversation_id"] == gid   # id đơn điệu
        # người ngoài nhóm không nhận được gì
        other = chat_router.event_stream(dung.id, None, never, heartbeat=0.2)
        await take(other, 2)
        await asyncio.to_thread(chat.send_text, an.id, gid, "chỉ nhóm thấy")
        assert (await take(other, 1))[0].startswith(": ping")
        await other.aclose()
        await gen.aclose()
        assert realtime.broker.connections(binh.id) == 0 and realtime.broker.connections(dung.id) == 0

    run(scenario())


def test_sse_backlog_after_reconnect(group, friends):
    a, gid = group
    an, binh, chi, _ = friends
    first = chat.send_text(an.id, gid, "tin 1")["id"]
    chat.send_text(chi.id, gid, "tin 2")
    chat.send_text(an.id, gid, "tin 3")

    async def scenario():
        gen = chat_router.event_stream(binh.id, first, never, heartbeat=0.2)
        chunks = await take(gen, 4)                                    # retry + 2 tin bù + ready
        texts = [parse(c)[2]["message"]["text"] for c in chunks[1:3]]
        assert texts == ["tin 2", "tin 3"] and parse(chunks[3])[1] == "ready"
        await gen.aclose()

    run(scenario())


def test_sse_resync_and_disconnect(group, friends, monkeypatch):
    a, gid = group
    an, binh, *_ = friends
    monkeypatch.setattr(realtime, "QUEUE_SIZE", 1)

    async def scenario():
        gen = chat_router.event_stream(binh.id, None, never, heartbeat=0.2)
        await take(gen, 2)
        for i in range(3):                                             # hàng đợi chỉ chứa 1 → 2 sự kiện bị bỏ
            await asyncio.to_thread(chat.send_text, an.id, gid, f"m{i}")
        first = parse((await take(gen, 1))[0])
        assert first[1] == "message"
        assert parse((await take(gen, 1))[0])[1] == "resync"
        await gen.aclose()
        flag = {"gone": False}

        async def gone():
            return flag["gone"]

        gen2 = chat_router.event_stream(binh.id, None, gone, heartbeat=0.2)
        await take(gen2, 2)
        flag["gone"] = True
        with pytest.raises(StopAsyncIteration):                        # ngắt kết nối: luồng tự kết thúc
            await asyncio.wait_for(gen2.__anext__(), 2)
        assert realtime.broker.connections(binh.id) == 0

    run(scenario())


def test_sse_connection_limit(client, friends, monkeypatch):
    monkeypatch.setattr(realtime, "MAX_STREAMS_PER_USER", 1)

    async def scenario():
        g1 = chat_router.event_stream(friends[0].id, None, never, heartbeat=0.2)
        await take(g1, 2)
        g2 = chat_router.event_stream(friends[0].id, None, never, heartbeat=0.2)
        first = parse((await take(g2, 1))[0])
        assert first[1] == "error"
        await g1.aclose()

    run(scenario())


def test_broker_is_per_user_and_thread_safe():
    async def scenario():
        b = realtime.InProcessBroker()
        s1, s2 = b.subscribe(1), b.subscribe(2)
        await asyncio.to_thread(b.publish, [1], {"type": "x", "n": 1})
        assert (await asyncio.wait_for(s1.queue.get(), 1))["n"] == 1
        assert s2.queue.empty()
        b.unsubscribe(s1)
        await asyncio.to_thread(b.publish, [1, 2], {"type": "x", "n": 2})   # user 1 đã huỷ đăng ký
        assert (await asyncio.wait_for(s2.queue.get(), 1))["n"] == 2 and b.connections(1) == 0

    run(scenario())


def test_sse_format():
    assert chat_router._sse({"type": "message", "id": 7, "x": "ốc"}) == (
        'id: 7\nevent: message\ndata: {"type": "message", "id": 7, "x": "ốc"}\n\n')
    assert chat_router._sse({"type": "ready"}).startswith("event: ready\n")      # không có id


def test_stream_requires_login(client):
    assert TestClient(api.app).get("/me/chat/stream").status_code == 401
    for method, path in (("get", "/me/chats"), ("get", "/me/chats/summary"), ("post", "/me/chats/direct")):
        assert getattr(TestClient(api.app), method)(path).status_code == 401, path
