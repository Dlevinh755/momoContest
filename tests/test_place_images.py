"""Ảnh riêng cho từng quán của video nhiều quán (app/extraction/place_images.py) và nút chụp lại ở admin."""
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
def _old_multi_job(url="https://tiktok.com/old", with_images=False):
    places = [_p("A", "00:10"), _p("B", "00:30")]
    if with_images:
        for p in places:
            p.image = "/place-img/x/y.jpg"
    jid = jobs.create_job(url)
    jobs.update_job(jid, "done", Extraction(places=places, thumbnail="https://cdn/cover.jpg", title="Top quán"), version=2)
    return jid


def _patch_download(monkeypatch, tmp_path):
    fake, calls = _fake_frames(tmp_path)
    monkeypatch.setattr(fetch, "fetch_metadata", lambda url: {"id": "1", "platform": "tiktok", "duration": 60, "_info": {}})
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


def test_find_multi_place_lists_only_jobs_missing_images(monkeypatch):
    missing = _old_multi_job("https://tiktok.com/a")
    done = _old_multi_job("https://tiktok.com/b", with_images=True)
    single = jobs.create_job("https://tiktok.com/c")
    jobs.update_job(single, "done", Extraction(places=[_p("A")]))
    assert [j["id"] for j in jobs.find_multi_place()] == [missing]
    assert {j["id"] for j in jobs.find_multi_place(only_missing=False)} == {missing, done}
    assert jobs.find_multi_place()[0]["places"] == 2 and jobs.find_multi_place()[0]["missing"] == 2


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
