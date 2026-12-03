"""Link quán dán vào chat: nhận diện, trích xuất cho người gửi, tự đăng thẻ quán vào cuộc trò chuyện."""
import pytest

from app.chat import links, realtime, service as chat
from app.core import db, ratelimit
from app.core.config import get_settings
from app.extraction import jobs, pipeline
from app.extraction.schema import Extraction
from app.places import maps_link, resolver, shared

from .test_chat import as_user, client, friends, group, make_friends, oc, people  # noqa: F401  (fixtures)


@pytest.fixture(autouse=True)
def sync_links(monkeypatch):
    """Việc xử lý link chạy ngay trong test thay vì luồng nền."""
    monkeypatch.setattr(links, "submit", lambda fn: fn())


def say(session, cid, text):
    ratelimit._hits.clear()
    r = session.post(f"/me/chats/{cid}/messages", json={"text": text})
    assert r.status_code == 201, r.text
    return r.json()


def place_names(session, cid):
    return [p["card"]["place"]["name"] for p in session.get(f"/me/chats/{cid}/places").json()]


def card_count(session, cid):
    return len([m for m in session.get(f"/me/chats/{cid}/messages").json()["messages"] if m["kind"] == "place"])


# ---------- nhận diện ----------
def test_find_recognises_supported_links_only():
    text = ("ăn thử nè https://vt.tiktok.com/ZS1abc/, kèm youtu.be/xyz) và https://example.com/a "
            "https://www.facebook.com/reel/1 https://maps.app.goo.gl/abc123 https://www.tiktok.com/@a/video/9")
    found = links.find(text)
    assert [(k, p) for _, k, p in found] == [("video", "tiktok"), ("video", "youtube"), ("video", "facebook")]
    assert found[0][0] == "https://vt.tiktok.com/ZS1abc/"                       # dấu câu cuối bị bỏ
    assert links.classify("https://maps.app.goo.gl/abc123") == ("maps", "google_maps")
    assert links.classify("https://tiktok.com/") is None                         # trang chủ không phải video
    assert links.find("không có link nào") == []


# ---------- video ----------
def test_video_link_saves_for_sender_and_posts_card_to_group(group, friends):
    a, cid = group
    b = as_user("binh")
    sent = say(a, cid, "Quán này ngon lắm https://www.tiktok.com/@oanh/video/111")
    assert sent["text"].startswith("Quán này ngon")                              # tin chữ giữ nguyên, chip chỉ là hiển thị
    (link,) = sent["links"]
    assert (link["platform"], link["kind"], link["status"], link["added"]) == ("tiktok", "video", "done", 1)

    assert place_names(a, cid) == ["Ốc Oanh"] and place_names(b, cid) == ["Ốc Oanh"]   # vào danh sách quán của nhóm
    assert [p["place"]["name"] for p in a.get("/me/places").json()] == ["Ốc Oanh"]     # quán vào thư viện người gửi
    assert b.get("/me/places").json() == []                                            # người nhận chưa tự động lưu
    card = next(m for m in b.get(f"/me/chats/{cid}/messages").json()["messages"] if m["kind"] == "place")
    assert card["sender"]["username"] == "anh" and "notes" not in card["card"]


def test_status_is_visible_to_other_members_in_history(group, friends):
    a, cid = group
    say(a, cid, "https://youtu.be/abc")
    msgs = as_user("chi").get(f"/me/chats/{cid}/messages").json()["messages"]
    text = next(m for m in msgs if m["kind"] == "text")
    assert text["links"][0]["status"] == "done" and text["links"][0]["platform"] == "youtube"


def test_same_place_is_not_posted_twice(group, friends):
    a, cid = group
    say(a, cid, "https://youtu.be/one")
    second = say(a, cid, "https://youtu.be/two")                                 # video khác nhưng cùng quán
    assert second["links"][0]["status"] == "done"
    assert (second["links"][0]["added"], second["links"][0]["already"]) == (0, 1)
    assert card_count(a, cid) == 1


def test_place_without_address_is_not_shared(client, group, friends, monkeypatch):
    a, cid = group
    monkeypatch.setattr(pipeline, "run", lambda jid, url: jobs.update_job(jid, "done", result=Extraction(places=[oc("Quán X", "")])))
    (link,) = say(a, cid, "https://youtu.be/noaddr")["links"]
    assert (link["status"], link["added"], link["skipped"]) == ("empty", 0, 1)
    assert card_count(a, cid) == 0
    assert [p["place"]["name"] for p in a.get("/me/places").json()] == ["Quán X"]       # vẫn lưu cho người gửi


def test_video_without_places_is_empty(client, group, friends, monkeypatch):
    a, cid = group
    monkeypatch.setattr(pipeline, "run", lambda jid, url: jobs.update_job(jid, "done", result=Extraction(places=[])))
    (link,) = say(a, cid, "https://youtu.be/none")["links"]
    assert link["status"] == "empty" and card_count(a, cid) == 0


def test_failed_job_shows_friendly_error(client, group, friends, monkeypatch):
    a, cid = group
    monkeypatch.setattr(pipeline, "run", lambda jid, url: jobs.update_job(jid, "download_failed", error="HTTP 403"))
    (link,) = say(a, cid, "https://youtu.be/blocked")["links"]
    assert link["status"] == "failed" and "Không tải được video" in link["error"]
    assert "403" not in link["error"]                                             # không lộ lỗi thô


def test_daily_limit_is_charged_to_sender_and_reported(client, group, friends, monkeypatch):
    a, cid = group
    monkeypatch.setenv("USER_DAILY_VIDEOS", "1")
    get_settings.cache_clear()
    assert say(a, cid, "https://youtu.be/first")["links"][0]["status"] == "done"
    (link,) = say(a, cid, "https://youtu.be/second")["links"]
    assert link["status"] == "limited" and "video mới hôm nay" in link["error"]
    assert card_count(a, cid) == 1


def test_only_first_three_links_are_processed(group, friends):
    a, cid = group
    sent = say(a, cid, "https://youtu.be/a https://youtu.be/b https://youtu.be/c https://youtu.be/d")
    assert len(sent["links"]) == 3


def test_text_without_supported_link_has_no_links(group, friends):
    a, cid = group
    sent = say(a, cid, "tối nay ăn gì https://example.com/trang")
    assert sent["links"] == [] and card_count(a, cid) == 0


# ---------- chờ job chạy nền ----------
def test_pending_until_job_finishes_then_posts(client, group, friends, monkeypatch):
    a, cid = group
    monkeypatch.setattr(pipeline, "submit", lambda jid, url: None)               # job còn đang xếp hàng
    sent = say(a, cid, "https://www.tiktok.com/@a/video/777")
    (link,) = sent["links"]
    assert link["status"] == "pending" and card_count(a, cid) == 0

    jid = next(iter(jobs.list_jobs(5))).id
    jobs.update_job(jid, "done", result=Extraction(places=[oc()]))
    shared.sync_job(jid)
    links.on_job_finished(jid)                                                   # listener của pipeline gọi hàm này
    links.on_job_finished(jid)                                                   # gọi lại không đăng trùng

    assert card_count(a, cid) == 1
    msgs = a.get(f"/me/chats/{cid}/messages").json()["messages"]
    assert next(m for m in msgs if m["kind"] == "text")["links"][0]["status"] == "done"


def test_message_updated_event_has_no_id(client, group, friends, monkeypatch):
    a, cid = group
    events = []
    monkeypatch.setattr(realtime.broker, "publish", lambda ids, ev: events.append(ev))
    say(a, cid, "https://youtu.be/ev")
    updated = [e for e in events if e["type"] == "message_updated"]
    assert updated and all("id" not in e for e in updated)                       # không kéo Last-Event-ID lùi
    assert updated[-1]["message"]["links"][0]["status"] == "done"
    assert any(e["type"] == "message" and e["message"]["kind"] == "place" for e in events)


def test_reconcile_finishes_links_whose_job_ended_during_restart(client, group, friends, monkeypatch):
    a, cid = group
    monkeypatch.setattr(pipeline, "submit", lambda jid, url: None)
    say(a, cid, "https://youtu.be/restart")
    jid = next(iter(jobs.list_jobs(5))).id
    jobs.update_job(jid, "error", error="server restarted")                       # server khởi động lại giữa chừng
    links.reconcile()
    msgs = a.get(f"/me/chats/{cid}/messages").json()["messages"]
    link = next(m for m in msgs if m["kind"] == "text")["links"][0]
    assert link["status"] == "failed" and "khởi động lại" in link["error"]


def test_sender_who_left_gets_no_card(client, group, friends, monkeypatch):
    a, cid = group
    binh = as_user("binh")
    monkeypatch.setattr(pipeline, "submit", lambda jid, url: None)
    say(binh, cid, "https://youtu.be/leaving")
    assert binh.post(f"/me/chats/{cid}/leave").status_code == 204
    jid = next(iter(jobs.list_jobs(5))).id
    jobs.update_job(jid, "done", result=Extraction(places=[oc()]))
    shared.sync_job(jid)
    links.on_job_finished(jid)
    assert card_count(a, cid) == 0                                                # nhóm không nhận thẻ từ người đã rời


def test_deleted_message_hides_link_state(group, friends):
    a, cid = group
    sent = say(a, cid, "https://youtu.be/del")
    assert a.delete(f"/me/chats/{cid}/messages/{sent['id']}").status_code == 204
    msgs = a.get(f"/me/chats/{cid}/messages").json()["messages"]
    assert next(m for m in msgs if m["id"] == sent["id"])["links"] == []


def test_direct_chat_works_the_same(client, friends):
    a = as_user("anh")
    cid = a.post("/me/chats/direct", json={"friend_id": friends[1].id}).json()["id"]
    (link,) = say(a, cid, "https://youtu.be/dm")["links"]
    assert link["status"] == "done" and place_names(as_user("binh"), cid) == ["Ốc Oanh"]


def test_unverified_signup_user_is_limited_not_charged(client, group, friends, monkeypatch):
    a, cid = group
    monkeypatch.setattr(type(friends[0]), "can_use_ai", property(lambda self: False), raising=False)
    # quyền nhắn tin cũng cần xác minh nên chặn từ đầu: không có dòng link nào được tạo, không tốn gì
    ratelimit._hits.clear()
    r = a.post(f"/me/chats/{cid}/messages", json={"text": "https://youtu.be/unverified"})
    assert r.status_code == 403
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM chat_links").fetchone()[0] == 0


# ---------- Google Maps ----------
def test_maps_link_saves_one_place_and_posts_card(client, group, friends, monkeypatch):
    a, cid = group
    monkeypatch.setattr(maps_link, "resolve", lambda url: {"name": "Quán Maps", "lat": 10.76, "lon": 106.70})
    monkeypatch.setattr(resolver, "reverse_geocode", lambda lat, lon: "12 Nguyễn Huệ, Quận 1")
    url = "https://maps.app.goo.gl/AbCdEf123"
    (link,) = say(a, cid, f"mình ở đây {url}")["links"]
    assert (link["kind"], link["platform"], link["status"], link["added"]) == ("maps", "google_maps", "done", 1)
    assert place_names(as_user("binh"), cid) == ["Quán Maps"]
    again = say(a, cid, url)["links"][0]                                          # dán lại: không thêm bản trùng
    assert (again["status"], again["added"], again["already"]) == ("done", 0, 1)
    assert len(a.get("/me/places").json()) == 1


def test_maps_link_without_address_stays_private(client, group, friends, monkeypatch):
    a, cid = group
    monkeypatch.setattr(maps_link, "resolve", lambda url: {"name": "Quán Không Địa Chỉ", "lat": 10.76, "lon": 106.70})
    monkeypatch.setattr(resolver, "reverse_geocode", lambda lat, lon: None)
    (link,) = say(a, cid, "https://maps.app.goo.gl/NoAddr1")["links"]
    assert link["status"] == "empty" and link["skipped"] == 1 and card_count(a, cid) == 0


def test_maps_link_error_is_reported(client, group, friends, monkeypatch):
    a, cid = group

    def boom(url):
        raise maps_link.MapsLinkError("Không đọc được link Google Maps này.")

    monkeypatch.setattr(maps_link, "resolve", boom)
    (link,) = say(a, cid, "https://maps.app.goo.gl/Broken1")["links"]
    assert link["status"] == "failed" and "Google Maps" in link["error"]


def test_blocked_sender_cards_are_hidden_from_blocker(client, group, friends):
    a, cid = group
    from app.social import service as social
    social.block(friends[1].id, friends[0].id)                                    # binh chặn anh
    say(a, cid, "https://youtu.be/blocked-view")
    b = as_user("binh")
    assert card_count(b, cid) == 0 and card_count(as_user("chi"), cid) == 1


# ---------- gửi quán thêm tại chỗ nhưng lúc tạo chưa tra được địa chỉ ----------
def test_spot_without_address_is_looked_up_when_sent(group, friends, monkeypatch):
    a, cid = group
    monkeypatch.setattr(resolver, "reverse_geocode", lambda lat, lon: None)           # lúc tạo OSM lỗi
    upid = shared.create_manual(friends[0].id, name="Ốc đêm", lat=10.76, lon=106.69)
    ratelimit._hits.clear()
    assert a.post(f"/me/chats/{cid}/messages", json={"place_id": upid}).status_code == 409      # vẫn lỗi: chưa tra được
    monkeypatch.setattr(resolver, "reverse_geocode", lambda lat, lon: "12 Vĩnh Khánh, Quận 4")   # OSM đã ổn lại
    ratelimit._hits.clear()
    r = a.post(f"/me/chats/{cid}/messages", json={"place_id": upid})
    assert r.status_code == 201, r.text
    assert r.json()["card"]["place"]["address"] == "12 Vĩnh Khánh, Quận 4"
    assert shared.list_places(friends[0].id)[0]["place"]["resolved_address"] == "12 Vĩnh Khánh, Quận 4"


def test_fill_address_keeps_user_typed_address(friends, monkeypatch):
    upid = shared.create_manual(friends[0].id, name="X", address="9 Khánh Hội, Quận 4", lat=10.76, lon=106.69)
    monkeypatch.setattr(resolver, "reverse_geocode", lambda lat, lon: pytest.fail("không được tra lại"))
    assert shared.fill_address_from_pos(friends[0].id, upid) is True
    assert shared.fill_address_from_pos(friends[1].id, upid) is False                  # của người khác
    no_pos = shared.create_manual(friends[0].id, address="1 A, Quận 1")
    assert shared.fill_address_from_pos(friends[0].id, no_pos) is True
