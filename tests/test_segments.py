"""Chia video dài thành đoạn gối nhau, gọi song song, gộp trùng (app/extraction/segments.py và nhánh trong pipeline)."""
import pytest

from app.core import openrouter
from app.core.config import get_settings
from app.extraction import pipeline, prompts, segments
from app.extraction.schema import LLMExtraction, Place


def P(name, addr=None, conf=0.9, **kw) -> Place:
    return Place(name=name, address=addr, confidence=conf, **kw)


# ---------- chia đoạn ----------
def test_plan_windows_short_or_unknown_is_not_split():
    assert segments.plan_windows(40, 45, 30, 4) == []
    assert segments.plan_windows(45, 45, 30, 4) == []
    assert segments.plan_windows(None, 45, 30, 4) == []
    assert segments.plan_windows(100, 45, 4, 4) == []            # cấu hình vô lý (đoạn ≤ phần gối) thì không chia


def test_plan_windows_overlap_and_cover_the_whole_video():
    w = segments.plan_windows(76, 45, 30, 4)
    assert w[0][0] == 0 and w[-1][1] == 76
    assert all(b[0] < a[1] for a, b in zip(w, w[1:])), "các đoạn phải gối nhau"
    assert all(e - s <= 30 + 15 for s, e in w)


def test_plan_windows_short_tail_is_merged_into_the_previous_window():
    w = segments.plan_windows(50, 45, 30, 4)      # phần dư ngắn → không có đoạn thứ ba ngắn ngủn
    assert w[-1][1] == 50 and len(w) == 2
    assert min(e - s for s, e in segments.plan_windows(95, 45, 30, 4)) >= 15


# ---------- mốc thời gian ----------
@pytest.mark.parametrize("ts,off,expect", [("00:12", 26, "00:38"), ("01:05", 60, "02:05"), ("abc", 30, "abc"),
                                           ("1:02:03", 0, "62:03")])
def test_shift_timestamp(ts, off, expect):
    assert segments.shift_timestamp(ts, off) == expect


def test_shift_places_changes_every_timestamp():
    p = segments.shift_places([P("A B", timestamps=["00:05", "00:09"])], 26)[0]
    assert p.timestamps == ["00:31", "00:35"]


# ---------- gộp trùng ----------
def test_merge_dedupes_a_place_seen_in_two_overlapping_windows():
    w1 = [P("Khải Ký Mì Gia", None, 0.7, dishes=["Hủ tiếu - 40k"], timestamps=["00:27"], evidence=["speech"])]
    w2 = [P("Khải Ký Mì Gia", "119 Vĩnh Viễn", 0.9, opening_hours="6:00-11:00", dishes=["Xá xíu"], timestamps=["00:29"],
            evidence=["onscreen"])]
    m = segments.merge_windows([w1, w2])
    assert len(m) == 1
    p = m[0]
    assert p.address == "119 Vĩnh Viễn" and p.opening_hours == "6:00-11:00" and p.confidence == 0.9
    assert p.dishes == ["Xá xíu", "Hủ tiếu - 40k"] and set(p.evidence) == {"speech", "onscreen"}


def test_merge_ignores_punctuation_in_names():
    m = segments.merge_windows([[P("Yabai-Ten Ramen", "1119 Hoàng Sa", 0.85)], [P("Yabai Ten Ramen", None, 0.6)]])
    assert len(m) == 1 and m[0].address == "1119 Hoàng Sa"


def test_merge_keeps_branches_with_different_house_numbers_apart():
    m = segments.merge_windows([[P("Cơm Tấm Nga", "746 Sư Vạn Hạnh")], [P("Cơm Tấm Nga", "12 Lê Lợi")]])
    assert [p.address for p in m] == ["746 Sư Vạn Hạnh", "12 Lê Lợi"]


def test_merge_does_not_join_generic_names_without_house_numbers():
    assert len(segments.merge_windows([[P("Quán Phở")], [P("Quán Phở")]])) == 2


def test_merge_keeps_order_and_ignores_unnamed():
    m = segments.merge_windows([[P("Quán Một A"), P(None, "1 X")], [P("Quán Hai B"), P("Quán Một A", "5 Y")]])
    assert [p.name for p in m] == ["Quán Một A", "Quán Hai B"] and m[0].address == "5 Y"


def test_merge_does_not_modify_its_inputs():
    a = P("Quán Ba C", None, 0.5)
    segments.merge_windows([[a], [P("Quán Ba C", "1 Z", 0.9)]])
    assert a.address is None and a.confidence == 0.5


# ---------- lời nhắc cho đoạn ----------
def test_windows_get_the_window_hint_in_the_prompt():
    t = prompts.build_user_text({"platform": "tiktok"}, "x", True, (26, 56))
    assert "00:26-00:56" in t and "ĐOẠN" in t
    assert "ĐOẠN" not in prompts.build_user_text({"platform": "tiktok"}, "x", True)


# ---------- trong pipeline ----------
def _setup(monkeypatch, tmp_path, duration, **env):
    monkeypatch.setenv("RESOLVER", "none")
    monkeypatch.setenv("VERIFY_ADDRESS", "false")
    monkeypatch.setenv("CHUNK_LONG_VIDEOS", "true")
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    get_settings.cache_clear()
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata",
                        lambda url: {"id": "1", "platform": "tiktok", "duration": duration})
    monkeypatch.setattr(pipeline.fetch, "download_audio", lambda *a: tmp_path / "v.mp4")
    monkeypatch.setattr(pipeline.fetch, "extract_audio",
                        lambda media, *a, **kw: tmp_path / f"{kw.get('name', 'a.mp3')}")
    monkeypatch.setattr(pipeline.fetch, "has_video", lambda m: True)
    monkeypatch.setattr(pipeline.fetch, "cut_clip", lambda video, start, length, dst: dst)
    monkeypatch.setattr(pipeline.fetch, "shrink_video", lambda clip, length, **kw: tmp_path / "s.mp4")
    monkeypatch.setattr(pipeline.openrouter, "transcribe",
                        lambda path, **k: openrouter.CallResult(text=f"lời {path.name}", cost_usd=0.0003))
    calls = []

    def fake_extract(meta, transcript, video, *, model, job_id, tier, window=None):
        calls.append((tier, window, transcript))
        if tier == 1:
            return LLMExtraction(places=[P("Tổng Hợp", None, 0.3)]), 0.0001
        i = len([c for c in calls if c[0] == 3])
        return LLMExtraction(places=[P(f"Quán Số {i}", f"{i} Lê Lợi", 0.9, timestamps=["00:10"])],
                             may_have_more_places=(i == 1)), 0.001

    monkeypatch.setattr(pipeline, "_extract", fake_extract)
    return calls


def test_long_video_is_split_into_parallel_windows_and_merged(monkeypatch, tmp_path):
    calls = _setup(monkeypatch, tmp_path, 76)
    out = pipeline.run_tiers("https://tiktok.com/x")
    windows = [c[1] for c in calls if c[0] == 3]
    assert len(windows) >= 2 and all(windows) and windows[0][0] == 0 and windows[-1][1] == 76
    ex = out.extraction
    assert ex.stopped_at_tier == 3 and len(ex.places) == len(windows)
    assert ex.may_have_more_places and ex.needs_review                  # một đoạn báo còn quán khác → cần xem lại
    assert ex.cost_usd == pytest.approx(0.0001 + len(windows) * (0.001 + 0.0003))
    assert ex.places[1].timestamps[0] == segments.shift_timestamp("00:10", windows[1][0])   # mốc đổi sang của cả video
    assert ex.transcript.startswith("[00:00] lời audio0.mp3") and "chunks" in ex.timings


def test_short_video_is_not_split(monkeypatch, tmp_path):
    calls = _setup(monkeypatch, tmp_path, 40)
    pipeline.run_tiers("https://tiktok.com/x")
    assert [c[1] for c in calls if c[0] == 3] == [None]


def test_chunking_is_off_by_default_and_can_be_turned_off(monkeypatch, tmp_path):
    calls = _setup(monkeypatch, tmp_path, 90, CHUNK_LONG_VIDEOS="false")
    pipeline.run_tiers("https://tiktok.com/x")
    assert [c[1] for c in calls if c[0] == 3] == [None]
    monkeypatch.delenv("CHUNK_LONG_VIDEOS")
    get_settings.cache_clear()
    assert get_settings().chunk_long_videos is False


def test_window_failure_keeps_tier1_result(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, 90)
    monkeypatch.setattr(pipeline.fetch, "shrink_video",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("ffmpeg lỗi")))
    out = pipeline.run_tiers("https://tiktok.com/x")
    assert out.status == "partial" and out.extraction.stopped_at_tier == 1 and out.extraction.needs_review
    assert "Tầng 3" in out.error


def test_windows_use_a_separate_folder_per_clip(monkeypatch, tmp_path):
    """shrink_video ghi scene.mp4 / even.mp4 cạnh file nguồn: các đoạn chạy song song không được dùng chung thư mục."""
    seen = []
    _setup(monkeypatch, tmp_path, 76)
    monkeypatch.setattr(pipeline.fetch, "cut_clip", lambda video, start, length, dst: seen.append(dst.parent) or dst)
    pipeline.run_tiers("https://tiktok.com/x")
    assert len(seen) == len({str(p) for p in seen}) >= 2
