"""Tải song song, huỷ khi không cần, dùng lại metadata, video dài, hàng đợi, kết nối dùng chung."""
import shutil
import subprocess
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app import api
from app.extraction import jobs
from app.core import budget
from app.places import library
from app.core import ratelimit
from app.core import db
from app.extraction import fetch
from app.core import openrouter
from app.extraction import pipeline
from app.assistant import search
from app.accounts import users
from app.core.config import get_settings
from app.core.openrouter import CallResult
from app.extraction.schema import Extraction, LLMExtraction, Place

REAL_SUBMIT = pipeline.submit  # conftest thay submit bằng bản chạy ngay

ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="cần ffmpeg")


def _settings(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    get_settings.cache_clear()


def _wait(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def _meta(**kw):
    return lambda url: {"id": "1", "platform": "youtube", "_info": {"raw": object()}, **kw}


# ---------- tải song song với tầng 1 ----------
def test_download_starts_before_tier1_finishes(monkeypatch, tmp_path):
    _settings(monkeypatch, RESOLVER="none")
    started = threading.Event()
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", _meta())
    monkeypatch.setattr(pipeline.fetch, "download_audio", lambda *a: started.set() or tmp_path / "m.m4a")
    monkeypatch.setattr(pipeline.fetch, "extract_audio", lambda *a: None)
    monkeypatch.setattr(pipeline.fetch, "has_video", lambda m: True)

    def fake(meta, transcript, video, *, model, job_id, tier):
        if tier == 1:
            assert started.wait(3), "chưa bắt đầu tải khi tầng 1 đang chạy"
        assert "_info" not in meta  # dữ liệu thô không được lọt vào prompt / DB
        return LLMExtraction(places=[Place(name="A", confidence=0.3 if tier == 1 else 0.9)]), 0.0

    monkeypatch.setattr(pipeline, "_extract", fake)
    out = pipeline.run_tiers("https://youtu.be/x")
    assert out.extraction.stopped_at_tier == 2 and "_info" not in out.meta


def test_tier1_success_does_not_wait_for_download(monkeypatch, tmp_path):
    _settings(monkeypatch, RESOLVER="none")
    cancelled = threading.Event()
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", _meta())

    def slow(url, workdir, info, cancel):
        workdir.mkdir(parents=True)
        (workdir / "media.mp4").write_bytes(b"x")
        if cancel.wait(5):
            cancelled.set()
        raise fetch.Cancelled

    monkeypatch.setattr(pipeline.fetch, "download_audio", slow)
    monkeypatch.setattr(pipeline, "_extract", lambda *a, **k: (LLMExtraction(places=[Place(name="A", confidence=0.95)]), 0.0))
    t0 = time.monotonic()
    out = pipeline.run_tiers("https://youtu.be/x", job_id=jobs.create_job("https://youtu.be/x"))
    assert time.monotonic() - t0 < 2 and out.extraction.stopped_at_tier == 1
    assert cancelled.wait(2)
    assert _wait(lambda: not any((tmp_path / "tmp").glob("*")))  # thư mục tạm được dọn


def test_download_failure_keeps_tier1(monkeypatch):
    _settings(monkeypatch, RESOLVER="none")
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", _meta())
    monkeypatch.setattr(pipeline.fetch, "download_audio",
                        lambda *a: (_ for _ in ()).throw(fetch.DownloadError("bị chặn")))
    monkeypatch.setattr(pipeline, "_extract", lambda *a, **k: (LLMExtraction(places=[Place(name="A", confidence=0.4)]), 0.0))
    out = pipeline.run_tiers("https://youtu.be/x")
    assert out.status == "download_failed" and out.extraction.places[0].name == "A"


# ---------- tầng 3 chỉ tải hình khi cần ----------
@pytest.mark.parametrize("muxed,downloads", [(True, 0), (False, 1)])
def test_tier3_downloads_video_only_when_media_has_no_picture(monkeypatch, tmp_path, muxed, downloads):
    _settings(monkeypatch, RESOLVER="none")
    calls = []
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", _meta())
    monkeypatch.setattr(pipeline.fetch, "download_audio", lambda *a: tmp_path / "m.mp4")
    monkeypatch.setattr(pipeline.fetch, "extract_audio", lambda *a: None)
    monkeypatch.setattr(pipeline.fetch, "has_video", lambda m: muxed)
    monkeypatch.setattr(pipeline.fetch, "download_video", lambda *a: calls.append(a) or tmp_path / "v.mp4")
    monkeypatch.setattr(pipeline.fetch, "shrink_video", lambda *a: tmp_path / "s.mp4")
    monkeypatch.setattr(pipeline, "_extract", lambda *a, tier, **k: (
        LLMExtraction(places=[Place(name="A", confidence=0.9 if tier == 3 else 0.3)]), 0.0))
    out = pipeline.run_tiers("https://youtu.be/x")
    assert out.extraction.stopped_at_tier == 3 and len(calls) == downloads


# ---------- video quá dài / trực tiếp ----------
def test_long_video_is_cut_and_skips_tier3(monkeypatch, tmp_path):
    _settings(monkeypatch, RESOLVER="none", MAX_VIDEO_SECONDS=600)
    cuts = []
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", _meta(duration=7200))
    monkeypatch.setattr(pipeline.fetch, "download_audio", lambda *a: tmp_path / "m.m4a")
    monkeypatch.setattr(pipeline.fetch, "extract_audio", lambda m, sec: cuts.append(sec))
    monkeypatch.setattr(pipeline.fetch, "shrink_video", lambda *a: pytest.fail("không được chạy tầng 3"))
    monkeypatch.setattr(pipeline, "_extract", lambda *a, **k: (LLMExtraction(places=[Place(name="A", confidence=0.2)]), 0.0))
    out = pipeline.run_tiers("https://youtu.be/x")
    assert cuts == [600] and out.extraction.stopped_at_tier == 2 and out.extraction.needs_review


def test_live_video_is_rejected_before_paying(monkeypatch):
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", _meta(is_live=True))
    monkeypatch.setattr(pipeline, "_extract", lambda *a, **k: pytest.fail("không được gọi model"))
    assert pipeline.run_tiers("https://youtu.be/x").status == "download_failed"


# ---------- dùng lại metadata khi tải ----------
class _FakeYdl:
    log: list = []
    fail_info = False

    def __init__(self, opts):
        self.out = opts["outtmpl"].replace("%(ext)s", "m4a")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    @staticmethod
    def sanitize_info(info, remove_private_keys=False):
        return dict(info)

    def process_ie_result(self, info, download):
        self.log.append("info")
        if self.fail_info:
            raise RuntimeError("403 hết hạn")
        open(self.out, "wb").close()

    def download(self, urls):
        self.log.append("url")
        open(self.out, "wb").close()


@pytest.mark.parametrize("fail,expected", [(False, ["info"]), (True, ["info", "url"])])
def test_download_reuses_info_and_falls_back(monkeypatch, tmp_path, fail, expected):
    _FakeYdl.log, _FakeYdl.fail_info = [], fail
    monkeypatch.setattr(fetch.yt_dlp, "YoutubeDL", _FakeYdl)
    f = fetch.download_audio("https://youtu.be/x", tmp_path / "w", {"id": "1"})
    assert f.name == "media.m4a" and _FakeYdl.log == expected


# ---------- ffmpeg thật ----------
@pytest.fixture
def clip(tmp_path):
    out = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x480:rate=10:duration=20",
                    "-f", "lavfi", "-i", "sine=frequency=300:duration=20", "-shortest", str(out)], check=True)
    return out


@ffmpeg
def test_shrink_falls_back_to_even_frames(clip, monkeypatch):
    s = fetch.shrink_video(clip, 20)  # testsrc không có đổi cảnh → lấy mẫu đều
    assert s.name == "even.mp4"
    assert get_settings().min_frames <= fetch.count_frames(s) <= get_settings().max_frames


@ffmpeg
def test_shrink_uses_scene_frames(tmp_path):
    out = tmp_path / "cuts.mp4"
    colors = ["red", "blue", "green", "white", "black", "yellow"]
    args = sum((["-f", "lavfi", "-i", f"color={c}:size=640x480:rate=10:duration=2"] for c in colors), [])
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args, "-filter_complex",
                    f"concat=n={len(colors)}:v=1:a=0", str(out)], check=True)
    s = fetch.shrink_video(out, 12)
    assert s.name == "scene.mp4" and fetch.count_frames(s) == len(colors)


@ffmpeg
def test_audio_is_cut(clip):
    assert fetch.has_video(clip)
    a = fetch.extract_audio(clip, 5)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(a)],
                               capture_output=True, text=True).stdout)
    assert dur < 5.5 and not fetch.has_video(a)


# ---------- hàng đợi ----------
def test_queue_limits_concurrency(monkeypatch):
    _settings(monkeypatch, MAX_CONCURRENT_JOBS=2)
    pipeline.shutdown_queue()
    lock, state = threading.Lock(), {"now": 0, "max": 0, "done": 0}

    def work(job_id, url):
        with lock:
            state["now"] += 1
            state["max"] = max(state["max"], state["now"])
        time.sleep(0.05)
        with lock:
            state["now"] -= 1
            state["done"] += 1

    monkeypatch.setattr(pipeline, "run", work)
    for i in range(6):
        REAL_SUBMIT(str(i), "u")
    assert _wait(lambda: state["done"] == 6) and state["max"] == 2
    pipeline.shutdown_queue()


@pytest.fixture
def client(monkeypatch):
    ratelimit._hits.clear()
    for n in ("nguoidung", "nguoikhac"):
        users.create_user(n, "matkhau-123456")
    monkeypatch.setattr(pipeline, "submit", lambda *a: None)  # job nằm chờ mãi
    with TestClient(api.app) as c:
        yield c


def _login(c, name):
    assert c.post("/auth/login", json={"username": name, "password": "matkhau-123456"}).status_code == 200


def test_same_link_in_flight_shares_job(client):
    _login(client, "nguoidung")
    a = client.post("/extract", json={"url": "https://youtu.be/a"}).json()
    _login(client, "nguoikhac")
    b = client.post("/extract", json={"url": "https://youtu.be/a?si=khac"}).json()
    assert a["job_id"] == b["job_id"]
    assert a["processing"] and b["processing"] and b["cached"]
    jobs.update_job(a["job_id"], "error", error="x")  # lỗi thì gửi lại được, tạo job mới
    assert client.post("/extract", json={"url": "https://youtu.be/a"}).json()["job_id"] != a["job_id"]


def test_progress_lists_only_own_active_jobs(client):
    _login(client, "nguoikhac")
    client.post("/extract", json={"url": "https://youtu.be/b"})
    _login(client, "nguoidung")
    jid = client.post("/extract", json={"url": "https://youtu.be/a"}).json()["job_id"]
    jobs.update_job(jid, "running")
    jobs.set_stage(jid, "asr")
    assert client.get("/me/progress").json() == [{"id": jid, "status": "running", "stage": "asr"}]
    jobs.update_job(jid, "done", result=Extraction())
    assert client.get("/me/progress").json() == []


def test_polling_does_not_use_up_action_limit(client, monkeypatch):
    _settings(monkeypatch, RATE_LIMIT_PER_MIN=5)
    _login(client, "nguoidung")
    for _ in range(60):
        assert client.get("/me/progress").status_code == 200
    assert client.get("/me/videos").status_code == 200


# ---------- tìm kiếm ----------
def test_search_limits(client, monkeypatch):
    _settings(monkeypatch, USER_DAILY_SEARCHES=2, DAILY_BUDGET_USD=0.01)
    monkeypatch.setattr(search, "search", lambda uid, q: {"query": {}, "results": []})
    _login(client, "nguoidung")
    q = {"q": "cafe"}
    assert [client.post("/me/search", json=q).status_code for _ in range(3)] == [200, 200, 429]
    _login(client, "nguoikhac")
    budget.log_call(None, "text", "m", 0, 0.02, 1)
    assert client.post("/me/search", json=q).status_code == 503


def test_small_library_skips_embedding(monkeypatch):
    u = users.create_user("timkiem", "matkhau-123456")
    jid = jobs.create_job("https://youtu.be/a")
    jobs.update_job(jid, "done", result=Extraction(places=[Place(name="Cafe Rừng")]))
    library.add_to_library(u.id, "https://youtu.be/a", jid)
    search._parse_cache.clear()
    monkeypatch.setattr(openrouter, "embed", lambda *a, **k: pytest.fail("không cần embedding"))
    monkeypatch.setattr(openrouter, "chat", lambda system, *a, **k: CallResult(
        '{"semantic_query": "cây xanh"}' if system == search.PARSE_SYSTEM
        else '{"results":[{"i":0,"score":9,"reason":"hợp"}]}', 0.0))
    res = search.search(u.id, "chỗ nhiều cây xanh")
    assert res["reranked"] and len(res["results"]) == 1


# ---------- kết nối dùng chung ----------
def test_openrouter_reuses_client_and_retries_dropped_connection(monkeypatch):
    _settings(monkeypatch, OPENROUTER_API_KEY="k")
    n = []

    def handler(req):
        n.append(req.url.path)
        if len(n) == 1:
            raise httpx.RemoteProtocolError("Server disconnected")
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}], "usage": {"cost": 0.1}})

    monkeypatch.setattr(openrouter, "_client", httpx.Client(transport=httpx.MockTransport(handler)))
    assert openrouter.chat("s", "u").cost_usd == 0.1
    assert len(n) == 2
