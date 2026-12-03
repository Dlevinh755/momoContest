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
    _settings(monkeypatch, RESOLVER="none", MERGE_TIER2="false")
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
        return LLMExtraction(places=[Place(name="Quán A", address="1 Lê Lợi", confidence=conf)]), 0.0001

    monkeypatch.setattr(pipeline, "_extract", fake_extract)
    out = pipeline.run_tiers("https://tiktok.com/x")
    assert tiers == [1, 2]
    assert out.extraction.stopped_at_tier == 2 and out.extraction.needs_review and out.status == "done"


def test_tier2_without_address_goes_to_tier3(monkeypatch, tmp_path):
    """Có tên + confidence 0.65 nhưng chưa có địa chỉ: địa chỉ thường chỉ hiện trên hình cuối video → lên tầng 3."""
    _settings(monkeypatch, RESOLVER="none", MERGE_TIER2="false")
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", lambda url: {"id": "1", "platform": "tiktok"})
    monkeypatch.setattr(pipeline.fetch, "download_audio", lambda *a: tmp_path / "v.mp4")
    monkeypatch.setattr(pipeline.fetch, "extract_audio", lambda *a: None)
    monkeypatch.setattr(pipeline.fetch, "has_video", lambda m: True)
    monkeypatch.setattr(pipeline.fetch, "shrink_video", lambda *a: tmp_path / "s.mp4")
    tiers = []

    def fake_extract(meta, transcript, video, *, model, job_id, tier):
        tiers.append(tier)
        addr = "263 Nguyễn Tri Phương" if tier == 3 else None
        return LLMExtraction(places=[Place(name="Hancook", address=addr, confidence=0.65 if tier < 3 else 0.9)]), 0.0001

    monkeypatch.setattr(pipeline, "_extract", fake_extract)
    out = pipeline.run_tiers("https://tiktok.com/x")
    assert tiers == [1, 2, 3] and out.extraction.places[0].address and not out.extraction.needs_review


# --- gộp tầng 2 vào tầng 3: một lời gọi có đủ caption + transcript + khung hình ---
def _merged_setup(monkeypatch, tmp_path, *, tier1_address=None):
    _settings(monkeypatch, RESOLVER="none")   # MERGE_TIER2 mặc định bật
    calls = []
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", lambda url: {"id": "1", "platform": "tiktok", "duration": 30})
    monkeypatch.setattr(pipeline.fetch, "download_audio", lambda *a: tmp_path / "v.mp4")
    monkeypatch.setattr(pipeline.fetch, "extract_audio", lambda *a: tmp_path / "a.mp3")
    monkeypatch.setattr(pipeline.fetch, "has_video", lambda m: True)
    monkeypatch.setattr(pipeline.openrouter, "transcribe",
                        lambda *a, **k: pipeline.openrouter.CallResult(text="Quán Hancook nè", cost_usd=0.0003))

    def fake_extract(meta, transcript, video, *, model, job_id, tier):
        calls.append((tier, transcript, video))
        addr = tier1_address if tier == 1 else "263 Nguyễn Tri Phương"
        return LLMExtraction(places=[Place(name="Hancook", address=addr, confidence=0.9)]), 0.0001

    monkeypatch.setattr(pipeline, "_extract", fake_extract)
    return calls


def test_merged_mode_makes_one_call_with_transcript_and_frames(monkeypatch, tmp_path):
    calls = _merged_setup(monkeypatch, tmp_path)
    monkeypatch.setattr(pipeline.fetch, "shrink_video", lambda *a: tmp_path / "s.mp4")
    out = pipeline.run_tiers("https://tiktok.com/x")
    assert [c[0] for c in calls] == [1, 3]                        # không còn lời gọi tầng 2
    assert calls[1][1] == "Quán Hancook nè" and calls[1][2] == tmp_path / "s.mp4"
    assert out.extraction.stopped_at_tier == 3 and not out.extraction.needs_review
    assert out.extraction.cost_usd == pytest.approx(0.0001 + 0.0003 + 0.0001)
    assert {"download", "asr", "shrink", "llm1", "llm3", "total"} <= set(out.extraction.timings)


def test_merged_mode_runs_asr_and_shrink_at_the_same_time(monkeypatch, tmp_path):
    import threading
    _merged_setup(monkeypatch, tmp_path)
    shrink_started, asr_started = threading.Event(), threading.Event()

    def shrink(*a):
        shrink_started.set()
        assert asr_started.wait(5), "ASR không chạy chồng với shrink"
        return tmp_path / "s.mp4"

    def asr(*a, **k):
        asr_started.set()
        assert shrink_started.wait(5), "shrink không chạy chồng với ASR"
        return pipeline.openrouter.CallResult(text="x", cost_usd=0.0)

    monkeypatch.setattr(pipeline.fetch, "shrink_video", shrink)
    monkeypatch.setattr(pipeline.openrouter, "transcribe", asr)
    assert pipeline.run_tiers("https://tiktok.com/x").extraction.stopped_at_tier == 3


def test_merged_mode_stops_at_tier1_when_caption_has_address(monkeypatch, tmp_path):
    calls = _merged_setup(monkeypatch, tmp_path, tier1_address="1 Lê Lợi")
    monkeypatch.setattr(pipeline.fetch, "shrink_video", lambda *a: pytest.fail("không được thu nhỏ video"))
    assert pipeline.run_tiers("https://tiktok.com/x").extraction.stopped_at_tier == 1
    assert [c[0] for c in calls] == [1]


def test_merged_mode_keeps_tier1_when_frames_fail(monkeypatch, tmp_path):
    _merged_setup(monkeypatch, tmp_path)
    monkeypatch.setattr(pipeline.fetch, "shrink_video", lambda *a: (_ for _ in ()).throw(RuntimeError("ffmpeg lỗi")))
    out = pipeline.run_tiers("https://tiktok.com/x")
    assert out.status == "partial" and out.extraction.stopped_at_tier == 1 and out.extraction.needs_review
    assert "Tầng 3" in out.error and "ffmpeg" in out.error


def test_merged_mode_downloads_picture_when_media_has_none(monkeypatch, tmp_path):
    _merged_setup(monkeypatch, tmp_path)
    got = []
    monkeypatch.setattr(pipeline.fetch, "has_video", lambda m: False)
    monkeypatch.setattr(pipeline.fetch, "download_video", lambda *a: got.append("dl") or tmp_path / "v2.mp4")
    monkeypatch.setattr(pipeline.fetch, "shrink_video", lambda video, *a: got.append(video.name) or tmp_path / "s.mp4")
    pipeline.run_tiers("https://youtu.be/x")
    assert got == ["dl", "v2.mp4"]


def test_tier3_still_missing_address_needs_review(monkeypatch, tmp_path):
    _settings(monkeypatch, RESOLVER="none")
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", lambda url: {"id": "1", "platform": "tiktok"})
    monkeypatch.setattr(pipeline.fetch, "download_audio", lambda *a: tmp_path / "v.mp4")
    monkeypatch.setattr(pipeline.fetch, "extract_audio", lambda *a: None)
    monkeypatch.setattr(pipeline.fetch, "has_video", lambda m: True)
    monkeypatch.setattr(pipeline.fetch, "shrink_video", lambda *a: tmp_path / "s.mp4")
    monkeypatch.setattr(pipeline, "_extract", lambda *a, **k: (LLMExtraction(places=[Place(name="A", confidence=0.95)]), 0.0))
    out = pipeline.run_tiers("https://tiktok.com/x")
    assert out.extraction.stopped_at_tier == 3 and out.extraction.needs_review


def test_require_address_can_be_turned_off(monkeypatch, tmp_path):
    _settings(monkeypatch, RESOLVER="none", REQUIRE_ADDRESS="false")
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", lambda url: {"id": "1", "platform": "tiktok"})
    monkeypatch.setattr(pipeline.fetch, "download_audio", lambda *a: tmp_path / "v.mp4")
    monkeypatch.setattr(pipeline.fetch, "extract_audio", lambda *a: None)
    monkeypatch.setattr(pipeline, "_extract", lambda *a, **k: (LLMExtraction(places=[Place(name="A", confidence=0.95)]), 0.0))
    assert pipeline.run_tiers("https://tiktok.com/x").extraction.stopped_at_tier == 1


def test_low_confidence_still_goes_to_tier3(monkeypatch, tmp_path):
    _settings(monkeypatch, RESOLVER="none")
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", lambda url: {"id": "1", "platform": "tiktok"})
    monkeypatch.setattr(pipeline.fetch, "download_audio", lambda *a: tmp_path / "v.mp4")
    monkeypatch.setattr(pipeline.fetch, "extract_audio", lambda *a: None)
    monkeypatch.setattr(pipeline.fetch, "has_video", lambda m: True)
    monkeypatch.setattr(pipeline.fetch, "shrink_video", lambda *a: tmp_path / "s.mp4")
    monkeypatch.setattr(pipeline, "_extract", lambda *a, tier, **k: (
        LLMExtraction(places=[Place(name="Quán A", address="1 Lê Lợi", confidence=0.9 if tier == 3 else 0.4)]), 0.0001))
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


# --- OPS-03: cuộc gọi lỗi, tổng hợp theo nền tảng / tầng, cảnh báo trước trần ---
def _calls():
    with db.connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM calls ORDER BY id")]


def test_failed_call_is_logged_and_error_still_raised(monkeypatch):
    import httpx
    from app.core import openrouter

    def boom(path, body):
        raise httpx.ConnectError("mạng đứt")

    monkeypatch.setattr(openrouter, "_post", boom)
    with pytest.raises(httpx.ConnectError):
        openrouter.chat("s", "u", job_id="j1", tier=1)
    with pytest.raises(httpx.ConnectError):
        openrouter.embed(["x"])
    rows = _calls()
    assert [(r["kind"], r["ok"], r["cost_usd"]) for r in rows] == [("text", 0, 0.0), ("embed", 0, 0.0)]
    assert rows[0]["job_id"] == "j1" and rows[0]["tier"] == 1


def test_migration_0012_defaults_ok_to_1():
    budget.log_call("j", "text", "m", 1, 0.001, 10)
    assert _calls()[0]["ok"] == 1


def _job(url, platform, status, cost_by_tier):
    jid = jobs.create_job(url)
    jobs.save_video(url, jid, {"platform": platform, "id": url[-3:]}, Extraction())
    jobs.update_job(jid, status)
    for tier, cost in cost_by_tier:
        budget.log_call(jid, "text", "m", tier, cost, 100 * tier)
    return jid


def test_spend_summary_by_platform_tier_latency_and_job_rates():
    from app.extraction import stats
    _job("https://tiktok.com/a", "tiktok", "done", [(1, 0.001), (2, 0.002)])
    _job("https://tiktok.com/b", "tiktok", "partial", [(1, 0.003)])
    _job("https://youtube.com/c", "youtube", "download_failed", [(1, 0.004)])
    _job("https://youtube.com/d", "youtube", "error", [])
    budget.log_call(None, "embed", "e", 0, 0.0005, 50)
    budget.log_call("lạ", "asr", "w", 2, 0.0, 999, ok=False)   # job chưa có video → "khac"

    s = budget.spend_summary(7, platform_of=stats.platform_of)
    plat = {p["platform"]: p for p in s["by_platform"]}
    assert plat["tiktok"]["cost"] == pytest.approx(0.006) and plat["tiktok"]["jobs"] == 2
    assert plat["youtube"]["cost"] == pytest.approx(0.004) and plat["youtube"]["jobs"] == 1
    assert plat["khac"]["calls"] == 1 and plat["khong_gan_video"]["cost"] == pytest.approx(0.0005)
    tier = {t["tier"]: t for t in s["by_tier"]}
    assert tier[1]["calls"] == 3 and tier[1]["cost"] == pytest.approx(0.008) and tier[2]["calls"] == 2
    assert s["calls"] == 6 and s["errors"] == 1 and s["error_rate"] == pytest.approx(1 / 6, abs=1e-4)
    kind = {k["kind"]: k for k in s["by_kind"]}
    assert kind["asr"]["error_rate"] == 1.0 and kind["asr"]["avg_ms"] is None   # lỗi không tính độ trễ
    assert kind["text"]["avg_ms"] == round((100 + 200 + 100 + 100) / 4) and kind["text"]["p95_ms"] == 200
    assert stats.status_counts(budget.window_start(7)) == {
        "done": 1, "partial": 1, "failed": 1, "error": 1, "total": 4, "done_rate": 0.25}


def test_p95_nearest_rank():
    assert budget._p95([]) is None
    assert budget._p95(list(range(1, 101))) == 95
    assert budget._p95([7]) == 7


def test_warn_flag_at_ratio(monkeypatch):
    _settings(monkeypatch, DAILY_BUDGET_USD=1, BUDGET_WARN_RATIO=0.8)
    budget.log_call(None, "text", "m", 1, 0.79, 10)
    assert budget.warn_state()["warn"] is False
    budget.log_call(None, "text", "m", 1, 0.01, 10)
    st = budget.warn_state()
    assert st["warn"] is True and st["over"] is False
    budget.log_call(None, "text", "m", 1, 0.3, 10)
    assert budget.warn_state()["over"] is True
    _settings(monkeypatch, DAILY_BUDGET_USD=0)   # không đặt trần thì không cảnh báo
    assert budget.warn_state()["warn"] is False


def test_warn_email_sent_once_per_day_to_admins_with_email(monkeypatch):
    from app.admin import alerts
    _settings(monkeypatch, DAILY_BUDGET_USD=1, BUDGET_WARN_RATIO=0.8)
    sent = []
    monkeypatch.setattr(alerts.mailer, "send", lambda to, subject, body: sent.append((to, subject)))
    users.create_user("khongmail", "matkhau-123456", is_admin=True)          # admin không có email
    users.create_user("thuong", "matkhau-123456", email="user@example.com")  # không phải admin
    budget.log_call(None, "text", "m", 1, 0.9, 10)
    assert sent == []   # chưa có admin nào có email → không gửi
    users.create_user("quantri", "matkhau-123456", is_admin=True, email="admin@example.com")
    budget.log_call(None, "text", "m", 1, 0.01, 10)   # hook tự gửi
    budget.log_call(None, "text", "m", 1, 0.01, 10)
    assert alerts.check() is False
    assert [to for to, _ in sent] == ["admin@example.com"] and "91%" in sent[0][1]
    monkeypatch.setattr(budget, "local_day", lambda: "2099-01-01")   # sang ngày mới
    assert alerts.check() is True and len(sent) == 2


def test_overview_returns_new_metrics(client, monkeypatch):
    _settings(monkeypatch, DAILY_BUDGET_USD=1, BUDGET_WARN_RATIO=0.8)
    _job("https://tiktok.com/z", "tiktok", "done", [(1, 0.85)])
    _login(client, "quantri")
    o = client.get("/admin/overview").json()
    sp = o["spend"]
    assert o["warn"] is True and o["over_budget"] is False and sp["warn"] is True
    assert sp["by_platform"][0]["platform"] == "tiktok" and sp["by_tier"][0]["tier"] == 1
    assert sp["jobs"]["done"] == 1 and sp["error_rate"] == 0.0
    assert {"avg_ms", "p95_ms", "error_rate"} <= set(sp["by_kind"][0])
