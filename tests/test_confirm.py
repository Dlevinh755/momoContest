"""P2 / CAP-03: ứng viên chi nhánh, trạng thái xác nhận, chọn lại chi nhánh, chia sẻ kèm lựa chọn."""
import pytest
from fastapi.testclient import TestClient

from app import api
from app.accounts import users
from app.core import db, ratelimit
from app.extraction import jobs
from app.extraction.schema import Extraction, Place, PlaceCandidate
from app.places import library, resolver, shared

CANDS = [
    PlaceCandidate(place_id="google:A", name="Tama Ramen Nguyễn Trãi", address="385 Nguyễn Trãi, Quận 1", lat=10.76,
                   lon=106.69, maps_url="https://maps.google.com/?cid=1", score=0.9),
    PlaceCandidate(place_id="google:B", name="Tama Ramen Hai Bà Trưng", address="12 Hai Bà Trưng, Quận 3", lat=10.78,
                   lon=106.70, maps_url="https://maps.google.com/?cid=2", score=0.8),
    PlaceCandidate(place_id="google:C", name="Tama Ramen Phú Nhuận", address="3 Phan Xích Long, Phú Nhuận", lat=10.8,
                   lon=106.68, score=0.7),
]


def save(user, url, **place_kw):
    base = dict(name="Tama Ramen", address="Nguyễn Trãi", district="Quận 1", confidence=0.9, place_id="google:A",
                resolved_address="385 Nguyễn Trãi, Quận 1", match=0.9, candidates=CANDS, lat=10.76, lon=106.69,
                maps_url="https://maps.google.com/?cid=1")
    base.update(place_kw)
    jid = jobs.create_job(url)
    jobs.update_job(jid, "done", result=Extraction(places=[Place(**base)], title="V", platform="youtube"))
    library.add_to_library(user.id, url, jid)
    shared.sync_job(jid, resurrect=True)
    return shared.list_places(user.id)[0]


@pytest.fixture
def two():
    return users.create_user("anh", "matkhau-an-123"), users.create_user("binh", "matkhau-binh-123")


# ---------- resolver giữ top-3 ----------
def test_resolve_keeps_top3_candidates_best_first():
    class R:
        name = "fake"

        def search(self, q):
            return [resolver.Candidate(place_id=f"x{i}", name=n, address=a, lat=1.0, lon=2.0, maps_url=None)
                    for i, (n, a) in enumerate([("Quán Bờ Kè", "5 Bờ Kè"), ("Tama Ramen", "385 Nguyễn Trãi"),
                                                ("Tama Ramen 2", "Quận 3"), ("Tama Ramen 3", "Quận 5"),
                                                ("Tama Ramen 4", "Quận 7")])]
    out = resolver.resolve(Place(name="Tama Ramen", address="385 Nguyễn Trãi"), R())
    assert len(out.candidates) == resolver.MAX_CANDIDATES == 3
    scores = [c.score for c in out.candidates]
    assert scores == sorted(scores, reverse=True)
    assert out.place_id == out.candidates[0].place_id == "x1" and out.match == out.candidates[0].score


def test_resolve_without_candidates_leaves_place_unchanged():
    class R:
        name = "fake"

        def search(self, q):
            return []
    out = resolver.resolve(Place(name="Quán lề đường"), R())
    assert out.candidates == [] and out.place_id is None


# ---------- trạng thái xác nhận ----------
def test_confirmation_states(two):
    a, _ = two
    assert save(a, "https://youtu.be/v1")["confirmation"] == "auto"
    # độ tin cậy thấp → chưa xác nhận
    b = users.create_user("chi", "matkhau-chi-123")
    assert save(b, "https://youtu.be/v2", confidence=0.5)["confirmation"] == "unconfirmed"
    c = users.create_user("dung", "matkhau-dung-123")
    assert save(c, "https://youtu.be/v3", place_id=None, match=None)["confirmation"] == "unconfirmed"


def test_confirmation_without_resolver_needs_only_confidence(monkeypatch, two):
    from app.core.config import get_settings
    monkeypatch.setenv("RESOLVER", "none")
    get_settings.cache_clear()
    a, _ = two
    assert save(a, "https://youtu.be/v4", place_id=None, match=None)["confirmation"] == "auto"


# ---------- chọn lại chi nhánh / sửa tay / xác nhận ----------
def test_pick_candidate_overrides_only_my_view(two):
    a, b = two
    mine = save(a, "https://youtu.be/v1", confidence=0.5)
    theirs = save(b, "https://youtu.be/v1", confidence=0.5)  # cùng video: cùng quán dùng chung
    assert shared.correct_place(a.id, mine["id"], candidate_index=1) is True
    e = shared.list_places(a.id)[0]
    assert e["confirmation"] == "user" and e["confirmed_at"]
    assert e["place"]["place_id"] == "google:B" and e["place"]["resolved_address"] == "12 Hai Bà Trưng, Quận 3"
    assert e["place"]["lat"] == 10.78 and e["place"]["maps_url"].endswith("cid=2")
    assert e["place"]["district"] is None   # quận của chi nhánh cũ không còn đúng
    assert e["place"]["candidates"]  # vẫn còn để chọn lại
    other = shared.list_places(b.id)[0]       # người khác không bị đổi
    assert other["place"]["place_id"] == "google:A" and other["confirmation"] == "unconfirmed"
    assert other["id"] == theirs["id"]


def test_pick_candidate_out_of_range(two):
    a, _ = two
    e = save(a, "https://youtu.be/v1")
    with pytest.raises(ValueError):
        shared.correct_place(a.id, e["id"], candidate_index=3)


def test_manual_edit_drops_old_location(two):
    a, _ = two
    e = save(a, "https://youtu.be/v1")
    assert shared.correct_place(a.id, e["id"], name="Tama Ramen Bình Thạnh", address="99 Xô Viết Nghệ Tĩnh") is True
    p = shared.list_places(a.id)[0]["place"]
    assert p["name"] == "Tama Ramen Bình Thạnh" and p["resolved_address"] == "99 Xô Viết Nghệ Tĩnh"
    assert p["place_id"] is None and p["lat"] is None and p["maps_url"] is None
    with pytest.raises(ValueError):
        shared.correct_place(a.id, e["id"], name="  ", address="")


def test_name_only_edit_keeps_location(two):
    a, _ = two
    e = save(a, "https://youtu.be/v1")
    shared.correct_place(a.id, e["id"], name="Tama Ramen (chính)")
    p = shared.list_places(a.id)[0]["place"]
    assert p["name"] == "Tama Ramen (chính)" and p["place_id"] == "google:A" and p["lat"] == 10.76


def test_confirm_keeps_ai_data_and_clear_reverts(two):
    a, _ = two
    e = save(a, "https://youtu.be/v1", confidence=0.5)
    assert shared.confirm_place(a.id, e["id"]) is True
    x = shared.list_places(a.id)[0]
    assert x["confirmation"] == "user" and x["place"]["place_id"] == "google:A"
    shared.correct_place(a.id, e["id"], candidate_index=2)
    assert shared.clear_correction(a.id, e["id"]) is True
    y = shared.list_places(a.id)[0]
    assert y["confirmation"] == "unconfirmed" and y["place"]["place_id"] == "google:A" and y["confirmed_at"] is None


def test_only_owner_can_change(two):
    a, b = two
    e = save(a, "https://youtu.be/v1")
    assert shared.correct_place(b.id, e["id"], candidate_index=0) is False
    assert shared.confirm_place(b.id, e["id"]) is False
    assert shared.clear_correction(b.id, e["id"]) is False


# ---------- chia sẻ kèm lựa chọn ----------
def test_card_and_snapshot_use_corrected_data(two):
    a, _ = two
    e = save(a, "https://youtu.be/v1", place_id=None, match=None, resolved_address=None, address=None)
    assert shared.chat_snapshot(a.id, e["id"], False) is None            # chưa có địa chỉ: chưa chia sẻ được
    shared.correct_place(a.id, e["id"], candidate_index=1)                # chọn chi nhánh → có địa chỉ
    snap = shared.chat_snapshot(a.id, e["id"], False)
    assert snap and snap["card"]["place"]["resolved_address"] == "12 Hai Bà Trưng, Quận 3"
    assert "candidates" not in snap["card"]["place"]                       # gợi ý không ra khỏi thư viện của chủ
    assert snap["correction"]["place_id"] == "google:B"


def test_friend_saving_from_snapshot_sees_chosen_branch(two):
    a, b = two
    e = save(a, "https://youtu.be/v1")
    shared.correct_place(a.id, e["id"], candidate_index=1)
    snap = shared.chat_snapshot(a.id, e["id"], False)
    assert shared.save_from_snapshot(b.id, snap, a.id) == "saved"
    got = shared.list_places(b.id)[0]
    assert got["place"]["place_id"] == "google:B" and got["confirmation"] == "friend"
    assert got["saved_from"] is not None and got["stars"] is None


def test_friend_saving_borrowed_gets_correction_but_own_video_wins(two):
    a, b = two
    e = save(a, "https://youtu.be/v1")
    shared.correct_place(a.id, e["id"], candidate_index=2)
    assert shared.save_borrowed(b.id, e["id"]) == "saved"
    assert shared.list_places(b.id)[0]["place"]["place_id"] == "google:C"
    # người thứ ba có video riêng của quán này: giữ dữ liệu từ video của họ, không nhận lựa chọn của người khác
    c = users.create_user("chi", "matkhau-chi-123")
    mine = save(c, "https://youtu.be/v1")
    assert shared.save_borrowed(c.id, e["id"]) == "already"
    assert mine["place"]["place_id"] == "google:A" and mine["confirmation"] == "auto"


def test_snapshot_correction_is_sanitized(two):
    _, b = two
    a = users.create_user("chi", "matkhau-chi-123")
    e = save(a, "https://youtu.be/v1")
    snap = shared.chat_snapshot(a.id, e["id"], False)
    snap["correction"] = {"place_id": "google:Z", "name": "Giả", "evil": "<script>", "lat": {"x": 1}}
    assert shared.save_from_snapshot(b.id, snap, a.id) == "saved"
    place = shared.list_places(b.id)[0]["place"]
    assert place["place_id"] == "google:Z" and "evil" not in place and place["lat"] == 10.76   # lat sai kiểu bị bỏ


# ---------- API ----------
def login(c, u, p):
    assert c.post("/auth/login", json={"username": u, "password": p}).status_code == 200


def test_api_patch_confirm_clear(two):
    ratelimit._hits.clear()
    a, _ = two
    e = save(a, "https://youtu.be/v1", confidence=0.5)
    with TestClient(api.app) as c:
        assert c.patch(f"/me/places/{e['id']}", json={"candidate_index": 0}).status_code == 401
        login(c, "anh", "matkhau-an-123")
        r = c.patch(f"/me/places/{e['id']}", json={"candidate_index": 1})
        assert r.status_code == 200 and r.json()["confirmation"] == "user"
        assert r.json()["place"]["place_id"] == "google:B"
        assert c.patch(f"/me/places/{e['id']}", json={"candidate_index": 7}).status_code == 400
        assert c.patch(f"/me/places/{e['id']}", json={}).status_code == 400
        assert c.patch("/me/places/9999", json={"candidate_index": 0}).status_code == 404
        r = c.delete(f"/me/places/{e['id']}/correction")
        assert r.status_code == 200 and r.json()["confirmation"] == "unconfirmed"
        r = c.post(f"/me/places/{e['id']}/confirm")
        assert r.status_code == 200 and r.json()["confirmation"] == "user"
        assert c.post("/me/places/9999/confirm").status_code == 404
    with db.connect() as conn:
        types = [r["type"] for r in conn.execute("SELECT type FROM user_events WHERE user_id=? ORDER BY id", (a.id,))]
    assert {"place_corrected", "place_confirmed", "place_correction_cleared"} <= set(types)


def test_api_cannot_touch_someone_elses_place(two):
    ratelimit._hits.clear()
    a, _ = two
    e = save(a, "https://youtu.be/v1")
    with TestClient(api.app) as c:
        login(c, "binh", "matkhau-binh-123")
        assert c.patch(f"/me/places/{e['id']}", json={"candidate_index": 0}).status_code == 404
        assert c.post(f"/me/places/{e['id']}/confirm").status_code == 404
        assert c.delete(f"/me/places/{e['id']}/correction").status_code == 404
