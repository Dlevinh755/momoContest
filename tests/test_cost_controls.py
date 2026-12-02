import pytest
from fastapi.testclient import TestClient

from app import api
from app.extraction import jobs
from app.core import budget
from app.core import ratelimit
from app.core import db
from app.extraction import pipeline
from app.accounts import users
from app.core.config import get_settings
from app.extraction.schema import Extraction, LLMExtraction, Place


def _settings(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    get_settings.cache_clear()


# --- dừng sau tầng 2 khi confidence ≥ 0.6, không chạy tầng 3 ---
def test_stops_at_tier2_with_medium_confidence(monkeypatch, tmp_path):
    _settings(monkeypatch, RESOLVER="none")
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", lambda url: {"id": "1", "platform": "tiktok"})
    monkeypatch.setattr(pipeline.fetch, "download_audio", lambda *a: tmp_path / "v.mp4")
    monkeypatch.setattr(pipeline.fetch, "extract_audio", lambda *a: None)
    monkeypatch.setattr(pipeline.fetch, "has_video", lambda m: True)
    monkeypatch.setattr(pipeline.fetch, "shrink_video",
                        lambda *a: (_ for _ in ()).throw(AssertionError("không được chạy tầng 3")))
    tiers = []

    def fake_extract(meta, transcript, video, *, model, job_id, tier):
        tiers.append(tier)
        conf = 0.5 if tier == 1 else 0.65
        return LLMExtraction(places=[Place(name="Quán A", confidence=conf)]), 0.0001

    monkeypatch.setattr(pipeline, "_extract", fake_extract)
    out = pipeline.run_tiers("https://tiktok.com/x")
    assert tiers == [1, 2]
    assert out.extraction.stopped_at_tier == 2 and out.extraction.needs_review


def test_low_confidence_still_goes_to_tier3(monkeypatch, tmp_path):
    _settings(monkeypatch, RESOLVER="none")
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", lambda url: {"id": "1", "platform": "tiktok"})
    monkeypatch.setattr(pipeline.fetch, "download_audio", lambda *a: tmp_path / "v.mp4")
    monkeypatch.setattr(pipeline.fetch, "extract_audio", lambda *a: None)
    monkeypatch.setattr(pipeline.fetch, "has_video", lambda m: True)
    monkeypatch.setattr(pipeline.fetch, "shrink_video", lambda *a: tmp_path / "s.mp4")
    monkeypatch.setattr(pipeline, "_extract", lambda *a, tier, **k: (
        LLMExtraction(places=[Place(name="Quán A", confidence=0.9 if tier == 3 else 0.4)]), 0.0001))
    out = pipeline.run_tiers("https://tiktok.com/x")
    assert out.extraction.stopped_at_tier == 3 and not out.extraction.needs_review


# --- giới hạn video mới / ngày và trần chi phí ---
@pytest.fixture
def client(monkeypatch):
    ratelimit._hits.clear()
    monkeypatch.setattr(pipeline, "run", lambda jid, url: jobs.update_job(jid, "done", result=Extraction()))
    users.create_user("nguoidung", "matkhau-123456")
    users.create_user("quantri", "matkhau-123456", is_admin=True)
    with TestClient(api.app) as c:
        yield c


def _login(c, name):
    assert c.post("/auth/login", json={"username": name, "password": "matkhau-123456"}).status_code == 200


def test_user_daily_limit_counts_only_new_videos(client, monkeypatch):
    _settings(monkeypatch, USER_DAILY_VIDEOS=2, DAILY_BUDGET_USD=0)
    _login(client, "nguoidung")
    assert client.post("/extract", json={"url": "https://youtu.be/a"}).status_code == 202
    assert client.post("/extract", json={"url": "https://youtu.be/b"}).status_code == 202
    r = client.post("/extract", json={"url": "https://youtu.be/c"})
    assert r.status_code == 429 and "2 video" in r.json()["detail"]
    # Video đã có kết quả vẫn gửi được (không tốn tiền)
    assert client.post("/extract", json={"url": "https://youtu.be/a"}).json()["cached"] is True


def test_admin_not_limited(client, monkeypatch):
    _settings(monkeypatch, USER_DAILY_VIDEOS=1, DAILY_BUDGET_USD=0)
    _login(client, "quantri")
    for v in "xyz":
        assert client.post("/extract", json={"url": f"https://youtu.be/{v}"}).status_code == 202


def test_daily_budget_blocks_new_videos(client, monkeypatch):
    _settings(monkeypatch, USER_DAILY_VIDEOS=0, DAILY_BUDGET_USD=0.01)
    _login(client, "quantri")
    assert client.post("/extract", json={"url": "https://youtu.be/m"}).status_code == 202
    budget.log_call(None, "text", "m", 1, 0.02, 100)  # vượt trần
    assert budget.spent_today() >= 0.02
    assert client.post("/extract", json={"url": "https://youtu.be/n"}).status_code == 503
    assert client.post("/extract", json={"url": "https://youtu.be/m"}).status_code == 202  # cached vẫn OK
