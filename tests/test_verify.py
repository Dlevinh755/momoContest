"""Đọc lại địa chỉ từ ảnh độ phân giải cao (app/extraction/verify.py) và cách pipeline dùng nó."""
import json

import pytest

from app.core import openrouter
from app.core.config import get_settings
from app.extraction import pipeline, verify
from app.extraction.schema import LLMExtraction, Place


def _p(**kw) -> Place:
    base = dict(name="Hancook", address="263 Nguyễn Tri Phương", evidence=["onscreen"], confidence=0.9,
                timestamps=["00:20"])
    return Place(**{**base, **kw})


# ---------- chọn quán và mốc thời gian ----------
def test_needs_verify_only_for_onscreen_addresses():
    assert verify.needs_verify(_p())
    assert verify.needs_verify(_p(evidence=["onscreen", "speech"]))
    assert not verify.needs_verify(_p(evidence=["onscreen", "caption"]))   # caption đã có địa chỉ
    assert not verify.needs_verify(_p(evidence=["speech"]))
    assert not verify.needs_verify(_p(address=None))
    assert not verify.needs_verify(_p(name=None))


@pytest.mark.parametrize("ts,sec", [("00:20", 20), ("1:05", 65), ("1:02:03", 3723), ("abc", None), ("", None), ("12", None)])
def test_parse_ts(ts, sec):
    assert verify.parse_ts(ts) == sec


def test_pick_times_surrounds_timestamps_and_clamps():
    t = verify.pick_times([_p(timestamps=["00:20"])], 60, 8)
    assert t == [18.5, 20.0, 21.5]
    assert verify.pick_times([_p(timestamps=["00:00"])], 60, 8) == [0.0, 1.5]            # không âm
    assert max(verify.pick_times([_p(timestamps=["00:59"])], 60, 8)) <= 59.8             # không vượt độ dài


def test_pick_times_falls_back_to_the_end_when_no_timestamps():
    t = verify.pick_times([_p(timestamps=[])], 40, 8)
    assert t and min(t) >= 37 and max(t) <= 39.8


def test_pick_times_caps_the_number_of_frames_evenly():
    places = [_p(name=f"Q{i}", timestamps=[f"00:{10 + 8 * i:02d}"]) for i in range(5)]
    t = verify.pick_times(places, 80, 8)
    assert len(t) == 8 and t == sorted(t) and t[0] < 10 and t[-1] > 40
    assert verify.pick_times([_p(evidence=["speech"])], 60, 8) == []                     # không có gì để đọc


# ---------- so khớp hai lần đọc ----------
@pytest.mark.parametrize("a,b,same", [
    ("263 Nguyễn Tri Phương, P. Diên Hồng", "263 Nguyễn Tri Phương, P. Điện Hồng", True),   # chỉ lệch phường
    ("263 Nguyễn Tri Phương", "263 Nguyen Tri Phuong, Quận 10", True),
    ("494/28 Hoà Hảo, F.8", "454/28 Hồ Hảo Hớn", False),                                    # sai số nhà
    ("350 Hoà Hảo, F.8, Q.10", "350 Hồ Hảo Hớn", False),                                    # sai tên đường
    ("1119 Hoàng Sa", "1119 Hoàng Sa, P. Nhiêu Lộc", True),
    ("15C Lê Thánh Tôn", "15C Lê Thánh Tôn, P. Sài Gòn", True),
    ("Hoàng Sa", "1119 Hoàng Sa", True),                                                     # một bên thiếu số nhà
])
def test_same_address(a, b, same):
    assert verify.same_address(a, b) is same


def test_apply_reads_agreement_keeps_everything():
    places = [_p()]
    agree, disagree = verify.apply_reads(places, {0: {"address": "263 Nguyễn Tri Phương, P. Diên Hồng", "confidence": 0.9}})
    assert (agree, disagree) == (1, 0)
    assert places[0].address == "263 Nguyễn Tri Phương" and places[0].confidence == 0.9


def test_apply_reads_disagreement_takes_the_more_confident_read_and_caps_confidence():
    places = [_p(address="350 Hồ Hảo Hớn", confidence=0.85)]
    agree, disagree = verify.apply_reads(places, {0: {"address": "350 Hoà Hảo", "confidence": 0.95}})
    assert (agree, disagree) == (0, 1)
    assert places[0].address == "350 Hoà Hảo" and places[0].confidence == verify.DISAGREE_CAP


def test_apply_reads_disagreement_keeps_first_read_when_it_was_more_confident():
    places = [_p(confidence=0.9)]
    verify.apply_reads(places, {0: {"address": "1 Lê Lợi", "confidence": 0.4}})
    assert places[0].address == "263 Nguyễn Tri Phương" and places[0].confidence == verify.DISAGREE_CAP


def test_apply_reads_ignores_empty_reads_and_places_it_should_not_touch():
    places = [_p(), _p(evidence=["caption"], address="9 A")]
    assert verify.apply_reads(places, {0: {"address": None}, 1: {"address": "1 B"}, 7: {"address": "x"}}) == (0, 0)
    assert places[1].address == "9 A"


def test_apply_reads_fills_missing_opening_hours_only():
    places = [_p(opening_hours=None), _p(name="B", opening_hours="6h-22h")]
    verify.apply_reads(places, {0: {"address": "263 Nguyễn Tri Phương", "opening_hours": "9h - 22h"},
                                1: {"address": "263 Nguyễn Tri Phương", "opening_hours": "1h"}})
    assert places[0].opening_hours == "9h - 22h" and places[1].opening_hours == "6h-22h"


def test_parse_reads_accepts_fences_and_skips_bad_items():
    r = verify.parse_reads('```json\n{"places":[{"i":1,"address":"x"},{"address":"no index"},{"i":"a"}]}\n```')
    assert list(r) == [1]
    with pytest.raises(ValueError):
        verify.parse_reads("không có json")


# ---------- verify(): gọi model một lần với ảnh ----------
def test_verify_sends_images_without_the_first_reading(monkeypatch, tmp_path):
    seen = {}

    def chat(system, user, **kw):
        seen.update(system=system, user=user, **kw)
        return openrouter.CallResult(text=json.dumps({"places": [{"i": 0, "address": "263 Nguyễn Tri Phương",
                                                                  "confidence": 0.9}]}), cost_usd=0.0004)

    monkeypatch.setattr(verify.openrouter, "chat", chat)
    frames = lambda video, times, h: [(t, tmp_path / f"{i}.jpg") for i, t in enumerate(times)]
    agree, disagree, cost = verify.verify(tmp_path / "v.mp4", [_p()], 60, height=1024, max_frames=8, model=None,
                                          job_id="j", extract_frames=frames)
    assert (agree, disagree, cost) == (1, 0, 0.0004)
    assert len(seen["images"]) == 3 and seen["tier"] == 3
    assert "263" not in seen["user"], "lần đọc thứ hai không được thấy địa chỉ của lần đầu"


def test_verify_labels_only_frames_that_exist(monkeypatch, tmp_path):
    monkeypatch.setattr(verify.openrouter, "chat", lambda s, u, **kw: (
        seen.append(u) or openrouter.CallResult(text='{"places":[]}', cost_usd=0.0)))
    seen: list = []
    frames = lambda video, times, h: [(times[1], tmp_path / "a.jpg")]          # mốc đầu và cuối bị lỗi
    verify.verify(tmp_path / "v.mp4", [_p()], 60, height=1024, max_frames=8, model=None, job_id=None,
                  extract_frames=frames)
    assert "khung 1: 00:20" in seen[0] and "khung 2" not in seen[0]


def test_verify_does_not_call_the_model_when_nothing_to_read(monkeypatch, tmp_path):
    monkeypatch.setattr(verify.openrouter, "chat", lambda *a, **k: pytest.fail("không được gọi model"))
    assert verify.verify(tmp_path / "v.mp4", [_p(evidence=["caption"])], 60, height=1024, max_frames=8, model=None,
                         job_id=None, extract_frames=lambda *a: pytest.fail("không được cắt khung")) == (0, 0, 0.0)
    assert verify.verify(tmp_path / "v.mp4", [_p()], 60, height=1024, max_frames=8, model=None, job_id=None,
                         extract_frames=lambda *a: []) == (0, 0, 0.0)


# ---------- trong pipeline ----------
def _run(monkeypatch, tmp_path, read, **env):
    monkeypatch.setenv("RESOLVER", "none")
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    get_settings.cache_clear()
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", lambda url: {"id": "1", "platform": "tiktok", "duration": 40})
    monkeypatch.setattr(pipeline.fetch, "download_audio", lambda *a: tmp_path / "v.mp4")
    monkeypatch.setattr(pipeline.fetch, "extract_audio", lambda *a: None)
    monkeypatch.setattr(pipeline.fetch, "has_video", lambda m: True)
    monkeypatch.setattr(pipeline.fetch, "shrink_video", lambda *a: tmp_path / "s.mp4")
    monkeypatch.setattr(pipeline.fetch, "extract_frames",
                        lambda video, times, h: [(t, tmp_path / f"{i}.jpg") for i, t in enumerate(times)])
    monkeypatch.setattr(pipeline, "_extract", lambda meta, tr, video, *, model, job_id, tier: (
        LLMExtraction(places=[_p(confidence=0.9 if tier == 3 else 0.3)]), 0.001))
    calls = []

    def chat(system, user, **kw):
        calls.append(kw)
        return read()

    monkeypatch.setattr(verify.openrouter, "chat", chat)
    return pipeline.run_tiers("https://tiktok.com/x"), calls


def test_pipeline_second_read_agrees(monkeypatch, tmp_path):
    out, calls = _run(monkeypatch, tmp_path, lambda: openrouter.CallResult(
        text='{"places":[{"i":0,"address":"263 Nguyễn Tri Phương","confidence":0.9}]}', cost_usd=0.0005))
    ex = out.extraction
    assert len(calls) == 1 and not ex.needs_review and ex.places[0].confidence == 0.9
    assert ex.cost_usd == pytest.approx(0.001 + 0.001 + 0.0005) and "verify" in ex.timings


def test_pipeline_second_read_disagrees_flags_review(monkeypatch, tmp_path):
    out, _ = _run(monkeypatch, tmp_path, lambda: openrouter.CallResult(
        text='{"places":[{"i":0,"address":"1 Lê Lợi","confidence":0.5}]}', cost_usd=0.0005))
    ex = out.extraction
    assert ex.needs_review and ex.places[0].address == "263 Nguyễn Tri Phương" and ex.places[0].confidence == 0.7


def test_pipeline_keeps_tier3_result_when_second_read_fails(monkeypatch, tmp_path):
    def boom():
        raise RuntimeError("402 Payment Required")
    out, _ = _run(monkeypatch, tmp_path, boom)
    assert out.status == "done" and out.extraction.places[0].address == "263 Nguyễn Tri Phương"
    assert out.extraction.stopped_at_tier == 3 and not out.extraction.needs_review


def test_pipeline_can_turn_the_second_read_off(monkeypatch, tmp_path):
    out, calls = _run(monkeypatch, tmp_path, lambda: pytest.fail("không được gọi"), VERIFY_ADDRESS="false")
    assert calls == [] and out.extraction.stopped_at_tier == 3
