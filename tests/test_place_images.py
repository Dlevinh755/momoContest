"""Ảnh riêng cho từng quán của video nhiều quán (app/extraction/place_images.py) và nút chụp lại ở admin."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app import api
from app.accounts import users
from app.core.config import get_settings
from app.extraction import fetch, jobs, pipeline, place_images, reextract
from app.extraction.schema import Extraction, LLMExtraction, Place
from app.places import shared


def _p(name, ts=None, **kw) -> Place:
    return Place(name=name, address=f"{name} street", timestamps=[ts] if ts else [], confidence=0.9, **kw)


def _fake_frames(tmp_path):
    """Thay fetch.extract_frames: mỗi mốc một file jpg giả (nội dung = mốc, để biết ảnh nào của mốc nào)."""
    calls = []

    def fake(video, times, height, prefix="vf"):
        calls.append((list(times), height, prefix))
        out = []
        for i, t in enumerate(times):
            f = tmp_path / f"{prefix}{i}.jpg"
            f.write_bytes(f"frame@{t}".encode())
            out.append((t, f))
        return out

    return fake, calls


def _fake_cover(monkeypatch, ok=True):
    """Bật COVER_IMAGES và thay phần tải mạng + ffmpeg: ảnh 'tải về' là bytes cố định, to_jpeg chỉ sao chép."""
    monkeypatch.setenv("COVER_IMAGES", "true")
    get_settings.cache_clear()
    fetched = []

    def fetch_image(url, dst):
        fetched.append(url)
        if not ok:
            return False
        dst.write_bytes(b"IMG:" + url.encode())
        return True

    monkeypatch.setattr(place_images, "_fetch_image", fetch_image)
    monkeypatch.setattr(fetch, "to_jpeg", lambda src, dst, h: dst.write_bytes(src.read_bytes()) and dst or dst)
    return fetched


# ---------- chọn mốc ----------
def test_pick_times_steps_back_from_each_timestamp():
    places = [_p("A", "00:10"), _p("B", "00:30"), _p("C", "00:50")]
    assert place_images.pick_times(places, 60, 2.0) == {0: 8.0, 1: 28.0, 2: 48.0}


def test_pick_times_does_not_step_back_past_the_previous_place():
    # B hiện lên ngay sau A: lùi 2s sẽ rơi vào cảnh của A, nên dừng ở sau mốc của A
    t = place_images.pick_times([_p("A", "00:10"), _p("B", "00:11")], 60, 2.0)
    assert t[0] == 8.0 and t[1] == 10.5 and t[1] > 10    # sau mốc A (10), không vượt mốc B (11)


def test_pick_times_never_before_the_start():
    assert place_images.pick_times([_p("A", "00:01"), _p("B", "00:20")], 60, 2.0)[0] == 0.0


def test_pick_times_same_timestamp_still_gives_different_frames():
    t = place_images.pick_times([_p("A", "00:10"), _p("B", "00:10"), _p("C", "00:10")], 60, 2.0)
    assert len(set(t.values())) == 3


def test_pick_times_spreads_evenly_without_timestamps():
    t = place_images.pick_times([_p("A"), _p("B"), _p("C"), _p("D")], 40, 2.0)
    assert t == {0: 3.0, 1: 13.0, 2: 23.0, 3: 33.0}    # giữa phần video của từng quán, rồi lùi 2s như quán có mốc
    # không biết độ dài video: vẫn khác nhau
    assert len(set(place_images.pick_times([_p("A"), _p("B")], None, 2.0).values())) == 2


def test_pick_times_clamps_to_the_video_and_falls_back_to_even_when_crowded():
    # cả ba mốc nằm sau hết video (mốc sai): dồn về cuối sẽ trùng khung → chia đều
    t = place_images.pick_times([_p("A", "09:00"), _p("B", "09:01"), _p("C", "09:02")], 30, 2.0)
    assert len(set(t.values())) == 3 and max(t.values()) <= 29.8
    assert t == {0: 5.0, 1: 15.0, 2: 25.0}


def test_pick_times_skips_unnamed_places_and_keeps_alignment():
    places = [_p("A", "00:05"), Place(name=None, timestamps=["00:07"]), _p("C", "00:20")]
    t = place_images.pick_times(places, 60, 2.0)
    assert set(t) == {0, 2}


def test_is_multi_needs_two_named_places():
    assert not place_images.is_multi([_p("A")])
    assert not place_images.is_multi([_p("A"), Place(name=None)])
    assert place_images.is_multi([_p("A"), _p("B")])


# ---------- chụp, lưu, phục vụ ----------
def test_capture_gives_every_place_its_own_file(monkeypatch, tmp_path):
    fake, calls = _fake_frames(tmp_path)
    monkeypatch.setattr(fetch, "extract_frames", fake)
    places = [_p("A", "00:10"), _p("B", "00:30")]
    assert place_images.capture(tmp_path / "v.mp4", "job1", places, 60) == 2
    assert calls[0][0] == [8.0, 28.0] and calls[0][1] == get_settings().place_image_height and calls[0][2] == "pi"
    urls = [p.image for p in places]
    assert all(u.startswith("/place-img/job1/") and u.endswith(".jpg") for u in urls) and urls[0] != urls[1]
    files = {f.name: f.read_bytes() for f in (place_images.images_root() / "job1").iterdir()}
    assert sorted(files.values()) == [b"frame@28.0", b"frame@8.0"]


def test_capture_keeps_old_image_when_a_frame_cannot_be_taken(monkeypatch, tmp_path):
    fake, _ = _fake_frames(tmp_path)
    monkeypatch.setattr(fetch, "extract_frames", lambda v, times, h, prefix="vf": fake(v, times[:1], h, prefix))
    places = [_p("A", "00:10", image="/place-img/job1/old.jpg"), _p("B", "00:30", image="/place-img/job1/oldb.jpg")]
    assert place_images.capture(tmp_path / "v.mp4", "job1", places, 60) == 1
    assert places[0].image != "/place-img/job1/old.jpg" and places[1].image == "/place-img/job1/oldb.jpg"


def test_capture_ignores_an_unsafe_job_id(monkeypatch, tmp_path):
    fake, calls = _fake_frames(tmp_path)
    monkeypatch.setattr(fetch, "extract_frames", fake)
    assert place_images.capture(tmp_path / "v.mp4", "../evil", [_p("A"), _p("B")], 60) == 0 and not calls


def test_prune_and_remove_jobs(monkeypatch, tmp_path):
    fake, _ = _fake_frames(tmp_path)
    monkeypatch.setattr(fetch, "extract_frames", fake)
    places = [_p("A", "00:10"), _p("B", "00:30")]
    place_images.capture(tmp_path / "v.mp4", "job1", places, 60)
    place_images.prune("job1", {places[0].image})
    assert [f.name for f in (place_images.images_root() / "job1").iterdir()] == [places[0].image.rsplit("/", 1)[-1]]
    place_images.prune("job1", set())
    assert not (place_images.images_root() / "job1").exists()
    place_images.capture(tmp_path / "v.mp4", "job2", places, 60)
    place_images.remove_jobs(["job2"])
    assert not (place_images.images_root() / "job2").exists()


def test_image_route_serves_only_valid_names(monkeypatch, tmp_path):
    fake, _ = _fake_frames(tmp_path)
    monkeypatch.setattr(fetch, "extract_frames", fake)
    places = [_p("A", "00:10"), _p("B", "00:30")]
    place_images.capture(tmp_path / "v.mp4", "job1", places, 60)
    with TestClient(api.app) as c:
        r = c.get(places[0].image)
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content == b"frame@8.0"
        assert "immutable" in r.headers["cache-control"]
        assert c.get("/place-img/job1/missing.jpg").status_code == 404
        assert c.get("/place-img/job1/..%2Ftest.db").status_code == 404
        assert c.get("/place-img/job1/x.txt").status_code == 404
        assert c.get("/place-img/..%2F/abcdef.jpg").status_code == 404


# ---------- trong pipeline ----------
def _run(monkeypatch, tmp_path, places, early=False, **env):
    monkeypatch.setenv("RESOLVER", "none")
    monkeypatch.setenv("VERIFY_ADDRESS", "false")
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    get_settings.cache_clear()
    fake, calls = _fake_frames(tmp_path)
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", lambda url: {"id": "1", "platform": "tiktok", "duration": 60})
    monkeypatch.setattr(pipeline.fetch, "download_audio", lambda *a: tmp_path / "v.mp4")
    monkeypatch.setattr(pipeline.fetch, "extract_audio", lambda *a: None)
    monkeypatch.setattr(pipeline.fetch, "has_video", lambda m: True)
    monkeypatch.setattr(pipeline.fetch, "shrink_video", lambda *a: tmp_path / "s.mp4")
    monkeypatch.setattr(pipeline.fetch, "extract_frames", fake)
    # early=True: caption đã đủ → dừng ở tầng 1, không có hình trong tay; mặc định chỉ tầng 3 mới đủ tin cậy
    monkeypatch.setattr(pipeline, "_extract", lambda meta, tr, video, *, model, job_id, tier: (
        LLMExtraction(places=[p.model_copy(update={"confidence": 0.9 if early or tier == 3 else 0.3}, deep=True)
                              for p in places]), 0.001))
    return pipeline.run_tiers("https://tiktok.com/x", job_id="jobp"), calls


def test_pipeline_captures_one_image_per_place_for_multi_place_video(monkeypatch, tmp_path):
    out, calls = _run(monkeypatch, tmp_path, [_p("A", "00:10"), _p("B", "00:30")])
    imgs = [p.image for p in out.extraction.places]
    assert all(imgs) and imgs[0] != imgs[1]
    assert "place_images" in out.extraction.timings


def test_run_backfills_images_when_the_pipeline_stopped_before_downloading_the_video(monkeypatch, tmp_path):
    """Caption có đủ địa chỉ → dừng ở tầng 1 → run_tiers không có video. run() tải bù để các quán không chung ảnh bìa."""
    _run(monkeypatch, tmp_path, [_p("A", "00:10"), _p("B", "00:30")], early=True)   # dựng mock tải / chụp
    monkeypatch.setattr(pipeline.fetch, "download_picture", lambda url, workdir, info=None, cancel=None: tmp_path / "v.mp4")
    jid = jobs.create_job("https://tiktok.com/x")
    pipeline.run(jid, "https://tiktok.com/x")
    res = jobs.get_job(jid).result
    assert res.stopped_at_tier == 1
    assert all(p.image for p in res.places) and res.places[0].image != res.places[1].image


def test_run_does_not_download_again_when_images_were_captured_in_the_pipeline(monkeypatch, tmp_path):
    _run(monkeypatch, tmp_path, [_p("A", "00:10"), _p("B", "00:30")])
    monkeypatch.setattr(place_images, "capture_from_url",
                        lambda *a, **k: pytest.fail("đã có ảnh, không được tải lại"))
    jid = jobs.create_job("https://tiktok.com/x")
    pipeline.run(jid, "https://tiktok.com/x")
    assert all(p.image for p in jobs.get_job(jid).result.places)


def test_run_survives_a_failed_backfill(monkeypatch, tmp_path):
    _run(monkeypatch, tmp_path, [_p("A", "00:10"), _p("B", "00:30")], early=True)
    monkeypatch.setattr(place_images, "capture_from_url", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("tải lỗi")))
    jid = jobs.create_job("https://tiktok.com/x")
    pipeline.run(jid, "https://tiktok.com/x")
    job = jobs.get_job(jid)
    assert job.status == "done" and [p.name for p in job.result.places] == ["A", "B"] and job.result.places[0].image is None


def test_run_does_not_backfill_a_single_place_video(monkeypatch, tmp_path):
    monkeypatch.setattr(place_images, "capture_from_url", lambda *a, **k: pytest.fail("không được tải"))
    _run(monkeypatch, tmp_path, [_p("A", "00:10")], early=True)
    jid = jobs.create_job("https://tiktok.com/x")
    pipeline.run(jid, "https://tiktok.com/x")
    assert jobs.get_job(jid).status == "done"


def test_pipeline_leaves_single_place_video_on_the_cover_image(monkeypatch, tmp_path):
    out, calls = _run(monkeypatch, tmp_path, [_p("A", "00:10")])
    assert out.extraction.places[0].image is None and not calls


def test_pipeline_can_turn_place_images_off(monkeypatch, tmp_path):
    out, calls = _run(monkeypatch, tmp_path, [_p("A", "00:10"), _p("B", "00:30")], PLACE_IMAGES="false")
    assert all(p.image is None for p in out.extraction.places) and not calls


def test_pipeline_keeps_the_result_when_capturing_fails(monkeypatch, tmp_path):
    def boom(*a, **k):
        raise RuntimeError("ffmpeg lỗi")
    monkeypatch.setattr(place_images, "capture", boom)
    out, _ = _run(monkeypatch, tmp_path, [_p("A", "00:10"), _p("B", "00:30")])
    assert out.status == "done" and [p.name for p in out.extraction.places] == ["A", "B"]


def test_parse_llm_drops_an_image_the_model_made_up():
    ex = pipeline.parse_llm('{"places":[{"name":"A","image":"/place-img/x/y.jpg"}]}')
    assert ex.places[0].image is None


# ---------- hiển thị ----------
def test_thumb_prefers_the_place_image_over_the_video_cover():
    res = Extraction(places=[_p("A", image="/place-img/j/a.jpg"), _p("B")], thumbnail="https://cdn/cover.jpg")
    assert shared._thumb(res, 0) == "/place-img/j/a.jpg"
    assert shared._thumb(res, 1) == "https://cdn/cover.jpg"
    assert shared._thumb(res, 9) == "https://cdn/cover.jpg"


def test_reextract_merge_adopts_an_image_only_for_places_without_one():
    old = [_p("Quán A", "00:10", image="/place-img/j/old.jpg"), _p("Quán B", "00:30")]
    new = [_p("Quán A", "00:10", image="/place-img/j/newa.jpg"), _p("Quán B", "00:30", image="/place-img/j/newb.jpg"),
           _p("Quán C", "00:50", image="/place-img/j/newc.jpg")]
    merged = reextract.merge_places(old, new)
    assert [p.image for p in merged] == ["/place-img/j/old.jpg", "/place-img/j/newb.jpg", "/place-img/j/newc.jpg"]


# ---------- chụp lại cho video cũ (admin) ----------
def _old_multi_job(url="https://tiktok.com/old", with_images=False, cover="https://cdn/cover.jpg"):
    places = [_p("A", "00:10"), _p("B", "00:30")]
    if with_images:
        for p in places:
            p.image = "/place-img/x/y.jpg"
    jid = jobs.create_job(url)
    jobs.update_job(jid, "done", Extraction(places=places, thumbnail=cover, title="Top quán"), version=2)
    return jid


def _patch_download(monkeypatch, tmp_path):
    fake, calls = _fake_frames(tmp_path)
    monkeypatch.setattr(fetch, "fetch_metadata", lambda url: {"id": "1", "platform": "tiktok", "duration": 60, "_info": {},
                                                          "thumbnail": "https://cdn.example/fresh.jpg"})
    monkeypatch.setattr(fetch, "download_picture", lambda url, workdir, info=None, cancel=None: tmp_path / "v.mp4")
    monkeypatch.setattr(fetch, "has_video", lambda m: True)
    monkeypatch.setattr(fetch, "extract_frames", fake)
    return calls


def test_recapture_images_updates_places_without_touching_anything_else(monkeypatch, tmp_path):
    _patch_download(monkeypatch, tmp_path)
    jid = _old_multi_job()
    out = reextract.recapture_images(jid)
    assert out.ok and out.cost == 0
    job = jobs.get_job(jid)
    assert job.status == "done" and job.result.thumbnail == "https://cdn/cover.jpg" and job.result.title == "Top quán"
    assert [p.name for p in job.result.places] == ["A", "B"]
    assert all(p.image for p in job.result.places) and job.result.places[0].image != job.result.places[1].image
    # chạy lại: ảnh cũ bị xoá, chỉ còn đúng 2 file
    reextract.recapture_images(jid)
    assert len(list((place_images.images_root() / jid).iterdir())) == 2


def test_recapture_images_refuses_single_place_and_failures(monkeypatch, tmp_path):
    _patch_download(monkeypatch, tmp_path)
    one = jobs.create_job("https://tiktok.com/one")
    jobs.update_job(one, "done", Extraction(places=[_p("A")]))
    assert not reextract.recapture_images(one).ok

    jid = _old_multi_job("https://tiktok.com/fail")
    monkeypatch.setattr(fetch, "download_picture", lambda *a, **k: (_ for _ in ()).throw(fetch.DownloadError("hết hạn")))
    out = reextract.recapture_images(jid)
    assert not out.ok and "hết hạn" in out.note
    assert all(p.image is None for p in jobs.get_job(jid).result.places)

    monkeypatch.setattr(fetch, "download_picture", lambda *a, **k: tmp_path / "v.mp4")
    monkeypatch.setattr(fetch, "has_video", lambda m: False)
    assert not reextract.recapture_images(jid).ok


def test_find_image_work_lists_expiring_covers_and_places_without_image():
    multi_missing = _old_multi_job("https://tiktok.com/a")
    multi_done = _old_multi_job("https://tiktok.com/b", with_images=True, cover="/place-img/x/cover-abc123.jpg")
    single_remote = jobs.create_job("https://tiktok.com/c")
    jobs.update_job(single_remote, "done", Extraction(places=[_p("A")], thumbnail="https://cdn/c.jpg"))
    single_local = jobs.create_job("https://tiktok.com/d")
    jobs.update_job(single_local, "done", Extraction(places=[_p("A")], thumbnail="/place-img/d/cover-abc123.jpg"))
    no_cover = jobs.create_job("https://tiktok.com/e")
    jobs.update_job(no_cover, "done", Extraction(places=[_p("A")]))

    work = {j["id"]: j for j in jobs.find_image_work()}
    assert set(work) == {multi_missing, single_remote}
    assert work[multi_missing]["places"] == 2 and work[multi_missing]["missing"] == 2 and work[multi_missing]["cover"]
    assert work[single_remote]["cover"] and work[single_remote]["missing"] == 0
    # "all" thêm video nhiều quán đã đủ ảnh (để chụp lại)
    assert set(j["id"] for j in jobs.find_image_work(only_missing=False)) == {multi_missing, multi_done, single_remote}


def test_delete_jobs_removes_the_image_folder(monkeypatch, tmp_path):
    _patch_download(monkeypatch, tmp_path)
    jid = _old_multi_job()
    reextract.recapture_images(jid)
    assert (place_images.images_root() / jid).exists()
    jobs.delete_jobs([jid])
    assert not (place_images.images_root() / jid).exists()


def test_admin_place_images_endpoints(monkeypatch, tmp_path):
    users.create_user("admin", "matkhau-admin-123", is_admin=True)
    users.create_user("user", "matkhau-user-123")
    _patch_download(monkeypatch, tmp_path)
    _fake_cover(monkeypatch)
    jid = _old_multi_job()
    monkeypatch.setattr("app.admin.reextract_api.submit",
                        lambda bid: __import__("app.admin.reextract_api", fromlist=["_run"])._run(bid))
    with TestClient(api.app) as c:
        assert c.get("/admin/place-images").status_code == 401
        c.post("/auth/login", json={"username": "user", "password": "matkhau-user-123"})
        assert c.get("/admin/place-images").status_code == 403
        assert c.post("/admin/place-images", json={"job_ids": [jid]}).status_code == 403
        c.post("/auth/logout")
        c.post("/auth/login", json={"username": "admin", "password": "matkhau-admin-123"})

        p = c.get("/admin/place-images").json()
        assert p["count"] == 1 and p["jobs"][0]["id"] == jid and p["jobs"][0]["missing"] == 2
        assert c.post("/admin/place-images", json={"job_ids": ["nope"]}).status_code == 409

        res = c.post("/admin/place-images", json={"job_ids": [jid]})
        assert res.status_code == 202
        state = c.get(f"/admin/reextract/{res.json()['batch_id']}").json()
        assert state["status"] == "done" and state["kind"] == "images" and state["done"] == 1 and state["failed"] == 0
        assert state["spent_usd"] == 0 and all(p["image"] for p in state["items"][0]["after"])
        assert state["items"][0]["cover"].startswith(f"/place-img/{jid}/cover-")
        assert c.get("/admin/place-images").json()["count"] == 0
        # ảnh phục vụ được
        assert c.get(state["items"][0]["after"][0]["image"]).status_code == 200


def test_images_batch_ignores_budget_and_cost_cap(monkeypatch, tmp_path):
    """Chụp lại ảnh không gọi model nên không bị chặn bởi trần chi phí ngày."""
    from app.core import budget
    users.create_user("admin", "matkhau-admin-123", is_admin=True)
    _patch_download(monkeypatch, tmp_path)
    jid = _old_multi_job()
    monkeypatch.setattr(budget, "over_budget", lambda: True)
    monkeypatch.setattr("app.admin.reextract_api.submit",
                        lambda bid: __import__("app.admin.reextract_api", fromlist=["_run"])._run(bid))
    with TestClient(api.app) as c:
        c.post("/auth/login", json={"username": "admin", "password": "matkhau-admin-123"})
        res = c.post("/admin/place-images", json={"job_ids": [jid]})
        assert res.status_code == 202
        assert c.get(f"/admin/reextract/{res.json()['batch_id']}").json()["done"] == 1


# ---------- ảnh bìa: URL của CDN có hạn → lưu bản của mình ----------
def test_public_https_only_allows_https_to_public_addresses():
    assert place_images._public_https("https://8.8.8.8/x.jpg")
    for bad in ("http://8.8.8.8/x.jpg", "https://127.0.0.1/x.jpg", "https://10.0.0.5/x.jpg",
                "https://169.254.169.254/latest/meta-data", "https://[::1]/x.jpg", "ftp://8.8.8.8/x", "https:///x", ""):
        assert not place_images._public_https(bad), bad


class _Resp:
    def __init__(self, status=200, headers=None, body=b"x", location=None):
        self.status_code = status
        self.headers = httpx.Headers({**(headers or {}), **({"location": location} if location else {})})
        self.is_redirect = location is not None
        self._body = body

    def iter_bytes(self):
        step = 1024 * 1024
        for i in range(0, len(self._body), step):
            yield self._body[i:i + step]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _serve(monkeypatch, responses):
    seen = []

    def stream(method, url, **kw):
        seen.append(url)
        assert kw.get("follow_redirects") is False        # tự theo chuyển hướng để kiểm tra từng chặng
        return responses.pop(0)

    monkeypatch.setattr(place_images.httpx, "stream", stream)
    monkeypatch.setattr(place_images, "_public_https", lambda u: u.startswith("https://good.") or u.startswith("https://8.8.8.8"))
    return seen


def test_fetch_image_checks_content_type_size_and_every_redirect_hop(monkeypatch, tmp_path):
    dst = tmp_path / "raw"
    seen = _serve(monkeypatch, [_Resp(302, location="/b.jpg"), _Resp(200, {"content-type": "image/webp"}, b"pixels")])
    assert place_images._fetch_image("https://good.cdn/a.jpg", dst) and dst.read_bytes() == b"pixels"
    assert seen == ["https://good.cdn/a.jpg", "https://good.cdn/b.jpg"]

    _serve(monkeypatch, [_Resp(200, {"content-type": "text/html"}, b"<html>")])
    assert not place_images._fetch_image("https://good.cdn/a.jpg", dst)                  # không phải ảnh
    _serve(monkeypatch, [_Resp(403, {"content-type": "image/jpeg"}, b"")])
    assert not place_images._fetch_image("https://good.cdn/a.jpg", dst)                  # URL hết hạn
    _serve(monkeypatch, [_Resp(200, {"content-type": "image/jpeg"}, b"0" * (place_images.COVER_MAX_BYTES + 1))])
    assert not place_images._fetch_image("https://good.cdn/a.jpg", dst)                  # quá lớn
    _serve(monkeypatch, [_Resp(302, location="https://169.254.169.254/latest")])
    assert not place_images._fetch_image("https://good.cdn/a.jpg", dst)                  # chuyển hướng vào mạng nội bộ
    _serve(monkeypatch, [_Resp(302, location="/n")] * 6)
    assert not place_images._fetch_image("https://good.cdn/a.jpg", dst)                  # chuyển hướng quá nhiều lần


def test_store_cover_saves_a_local_copy_and_replaces_the_previous_one(monkeypatch):
    fetched = _fake_cover(monkeypatch)
    url1 = place_images.store_cover("jobc", "https://cdn.example/a.jpg")
    assert url1.startswith("/place-img/jobc/cover-") and place_images.is_local(url1)
    url2 = place_images.store_cover("jobc", "https://cdn.example/b.jpg")
    assert url2 != url1 and fetched == ["https://cdn.example/a.jpg", "https://cdn.example/b.jpg"]
    files = list((place_images.images_root() / "jobc").iterdir())
    assert [f.name for f in files] == [url2.rsplit("/", 1)[-1]] and files[0].read_bytes() == b"IMG:https://cdn.example/b.jpg"
    # prune (chụp lại ảnh quán) không được xoá ảnh bìa
    place_images.prune("jobc", set())
    assert (place_images.images_root() / "jobc" / url2.rsplit("/", 1)[-1]).exists()
    # đã là bản lưu thì giữ nguyên, không tải
    assert place_images.store_cover("jobc", url2) == url2 and len(fetched) == 2
    # route phục vụ được tên cover-
    with TestClient(api.app) as c:
        r = c.get(url2)
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"


def test_store_cover_returns_none_instead_of_failing(monkeypatch):
    assert place_images.store_cover("jobc", "https://cdn.example/a.jpg") is None        # COVER_IMAGES tắt (conftest)
    _fake_cover(monkeypatch, ok=False)
    assert place_images.store_cover("jobc", "https://cdn.example/a.jpg") is None        # URL hết hạn
    assert place_images.store_cover("jobc", None) is None and place_images.store_cover("../x", "https://a.b/c.jpg") is None
    assert not (place_images.images_root() / "jobc").exists()
    _fake_cover(monkeypatch)
    monkeypatch.setattr(fetch, "to_jpeg", lambda *a: (_ for _ in ()).throw(RuntimeError("ffmpeg lỗi")))
    assert place_images.store_cover("jobc", "https://cdn.example/a.jpg") is None        # không đọc được ảnh
    assert not (place_images.images_root() / "jobc").exists()


def test_run_stores_the_cover_and_falls_back_to_the_original_url(monkeypatch, tmp_path):
    _run(monkeypatch, tmp_path, [_p("A", "00:10")])
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", lambda url: {
        "id": "1", "platform": "tiktok", "duration": 60, "thumbnail": "https://cdn.example/sig.jpg?x-expires=1"})
    _fake_cover(monkeypatch)
    jid = jobs.create_job("https://tiktok.com/x")
    pipeline.run(jid, "https://tiktok.com/x")
    assert jobs.get_job(jid).result.thumbnail.startswith(f"/place-img/{jid}/cover-")

    _fake_cover(monkeypatch, ok=False)           # không tải được: giữ URL gốc, job vẫn xong
    jid2 = jobs.create_job("https://tiktok.com/y")
    pipeline.run(jid2, "https://tiktok.com/y")
    job = jobs.get_job(jid2)
    assert job.status == "done" and job.result.thumbnail == "https://cdn.example/sig.jpg?x-expires=1"


def test_reextract_job_moves_an_expiring_cover_to_local_storage(monkeypatch):
    _fake_cover(monkeypatch)
    jid = jobs.create_job("https://tiktok.com/r")
    jobs.update_job(jid, "done", Extraction(places=[_p("Quán A", "00:10")], thumbnail="https://cdn.example/old?x-expires=1"))
    monkeypatch.setattr(pipeline, "run_tiers", lambda *a, **k: pipeline.RunOutput(
        extraction=Extraction(places=[_p("Quán A", "00:10")]), meta={"thumbnail": "https://cdn.example/fresh"}))
    assert reextract.reextract_job(jid).ok
    assert jobs.get_job(jid).result.thumbnail.startswith(f"/place-img/{jid}/cover-")


def test_recapture_images_stores_the_cover_of_a_single_place_video(monkeypatch, tmp_path):
    _patch_download(monkeypatch, tmp_path)
    _fake_cover(monkeypatch)
    jid = jobs.create_job("https://tiktok.com/single")
    jobs.update_job(jid, "done", Extraction(places=[_p("A")], thumbnail="https://cdn.example/old?x-expires=1"))
    out = reextract.recapture_images(jid)
    assert out.ok and out.cover and jobs.get_job(jid).result.thumbnail == out.cover
    assert [p.image for p in jobs.get_job(jid).result.places] == [None]
    again = reextract.recapture_images(jid)                       # đã có bản lưu: không làm gì
    assert not again.ok and "đã có ảnh bìa" in again.note


def test_recapture_images_keeps_the_cover_when_frame_capture_fails(monkeypatch, tmp_path):
    _patch_download(monkeypatch, tmp_path)
    _fake_cover(monkeypatch)
    monkeypatch.setattr(fetch, "download_picture", lambda *a, **k: (_ for _ in ()).throw(fetch.DownloadError("lỗi tải")))
    jid = _old_multi_job()
    out = reextract.recapture_images(jid)
    assert out.ok and out.cover and "lỗi tải" in out.note                   # làm được một phần thì vẫn lưu phần đó
    job = jobs.get_job(jid)
    assert job.result.thumbnail == out.cover and all(p.image is None for p in job.result.places)


def test_recapture_images_fails_when_nothing_could_be_done(monkeypatch, tmp_path):
    _patch_download(monkeypatch, tmp_path)
    _fake_cover(monkeypatch, ok=False)
    jid = jobs.create_job("https://tiktok.com/gone")
    jobs.update_job(jid, "done", Extraction(places=[_p("A")], thumbnail="https://cdn.example/old"))
    out = reextract.recapture_images(jid)
    assert not out.ok and "ảnh bìa" in out.note
    assert jobs.get_job(jid).result.thumbnail == "https://cdn.example/old"
