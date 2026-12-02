"""P1: tiếp nhận link, thông báo lỗi dễ hiểu, event đo phễu, nhãn nền tảng của nguồn."""
import pytest
from fastapi.testclient import TestClient

from app import api
from app.accounts import users
from app.core import db, ratelimit, urls
from app.extraction import jobs, pipeline
from app.extraction.messages import friendly_error
from app.extraction.schema import Extraction, Place
from app.places import library, shared


@pytest.mark.parametrize("url,expected", [
    ("https://vt.tiktok.com/ZS123/", "tiktok"),
    ("https://www.youtube.com/shorts/abc", "youtube"),
    ("youtu.be/abc", "youtube"),
    ("https://m.facebook.com/reel/123", "facebook"),
    ("https://fb.watch/abc/", "facebook"),
    ("https://www.tiktok.com/", None),            # trang chủ không phải video
    ("https://shopee.vn/x", None),
    ("https://maps.app.goo.gl/abc", None),
    ("https://nottiktok.com/x", None),
])
def test_platform_of(url, expected):
    assert urls.platform_of(url) == expected


def test_extract_rejects_unsupported_link_before_any_job(monkeypatch):
    ratelimit._hits.clear()
    users.create_user("nguoidung", "matkhau-123456")
    monkeypatch.setattr(pipeline, "submit", lambda *a: pytest.fail("không được tạo job"))
    with TestClient(api.app) as c:
        c.post("/auth/login", json={"username": "nguoidung", "password": "matkhau-123456"})
        r = c.post("/extract", json={"url": "https://shopee.vn/san-pham"})
        assert r.status_code == 400
        assert "TikTok" in r.json()["detail"]
    assert jobs.count() == 0


@pytest.mark.parametrize("status,error,review,expect", [
    ("done", None, False, None),
    ("done", None, True, "kiểm tra lại"),
    ("partial", "Tầng 2 lỗi: ValueError: boom", False, "một phần"),
    ("download_failed", "Video đang phát trực tiếp, hãy thử lại khi đã phát xong", False, "trực tiếp"),
    ("download_failed", "ERROR: [youtube] Sign in to confirm you're not a bot", False, "Không tải được"),
    ("error", "server restarted", False, "khởi động lại"),
    ("error", "KeyError: 'x'", False, "Thử lại"),
])
def test_friendly_error(status, error, review, expect):
    msg = friendly_error(status, error, review)
    if expect is None:
        assert msg is None
    else:
        assert expect in msg
        assert "Sign in" not in msg and "KeyError" not in msg  # không lộ lỗi thô


def test_job_exposes_error_message():
    jid = jobs.create_job("https://youtu.be/e1")
    jobs.update_job(jid, "download_failed", error="ERROR: Private video")
    job = jobs.get_job(jid)
    assert job.error == "ERROR: Private video"
    assert "riêng tư" in job.error_message


def _events(uid):
    with db.connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT type, job_id, data FROM user_events WHERE user_id=? AND type='extraction_finished'", (uid,))]


def test_run_logs_extraction_finished_for_every_owner(monkeypatch):
    a = users.create_user("anh", "matkhau-an-123")
    b = users.create_user("binh", "matkhau-binh-123")
    url = "https://youtu.be/ev1"
    jid = jobs.create_job(url)
    library.add_to_library(a.id, url, jid)
    library.add_to_library(b.id, url, jid)
    ex = Extraction(places=[Place(name="Ốc Oanh", address="534 Vĩnh Khánh", district="Quận 4", confidence=0.9)],
                    stopped_at_tier=2, platform="youtube")
    monkeypatch.setattr(pipeline, "run_tiers", lambda u, job_id=None, **kw: pipeline.RunOutput(extraction=ex, meta={}))
    pipeline.run(jid, url)
    for u in (a, b):
        evs = _events(u.id)
        assert len(evs) == 1 and evs[0]["job_id"] == jid
        assert '"status": "done"' in evs[0]["data"] and '"platform": "youtube"' in evs[0]["data"]
        assert '"stopped_at_tier": 2' in evs[0]["data"]


def test_run_logs_extraction_finished_on_crash(monkeypatch):
    a = users.create_user("anh", "matkhau-an-123")
    url = "https://www.tiktok.com/@x/video/1"
    jid = jobs.create_job(url)
    library.add_to_library(a.id, url, jid)

    def boom(u, job_id=None, **kw):
        raise RuntimeError("hỏng")
    monkeypatch.setattr(pipeline, "run_tiers", boom)
    pipeline.run(jid, url)
    evs = _events(a.id)
    assert len(evs) == 1
    assert '"status": "error"' in evs[0]["data"] and '"platform": "tiktok"' in evs[0]["data"]


def test_video_submitted_records_platform(monkeypatch):
    ratelimit._hits.clear()
    u = users.create_user("nguoidung", "matkhau-123456")
    monkeypatch.setattr(pipeline, "run", lambda jid, url: jobs.update_job(jid, "done", result=Extraction()))
    with TestClient(api.app) as c:
        c.post("/auth/login", json={"username": "nguoidung", "password": "matkhau-123456"})
        assert c.post("/extract", json={"url": "https://youtu.be/p1"}).status_code == 202
    with db.connect() as conn:
        data = conn.execute("SELECT data FROM user_events WHERE user_id=? AND type='video_submitted'",
                            (u.id,)).fetchone()["data"]
    assert '"platform": "youtube"' in data


def test_sources_carry_platform_and_status():
    u = users.create_user("anh", "matkhau-an-123")
    url = "https://youtu.be/s1"
    jid = jobs.create_job(url)
    jobs.update_job(jid, "partial", error="Tầng 3 lỗi", result=Extraction(
        places=[Place(name="Ốc Oanh", address="534 Vĩnh Khánh", district="Quận 4", confidence=0.9)],
        title="Video", thumbnail="t.jpg", platform="youtube", needs_review=True))
    library.add_to_library(u.id, url, jid)
    shared.sync_job(jid, resurrect=True)
    src = shared.list_places(u.id)[0]["sources"][0]
    assert src["platform"] == "youtube" and src["status"] == "partial" and src["needs_review"] is True
    card = shared.public_card(shared.list_places(u.id)[0], with_rating=False)
    assert card["source"]["platform"] == "youtube"
    assert "status" not in card["source"] and "needs_review" not in card["source"]
