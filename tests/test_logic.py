import pytest

from app.extraction import pipeline
from app.extraction import jobs
from app.places import resolver as places
from app.extraction.pipeline import is_done, parse_llm
from app.extraction.schema import LLMExtraction, Place


def _p(**kw) -> Place:
    base = dict(name="Ốc Oanh", confidence=0.9, place_id="osm:n/1", match=0.8)
    return Place(**{**base, **kw})


# --- điều kiện dừng ---
def test_done_when_all_good():
    assert is_done(LLMExtraction(places=[_p(), _p(name="Ốc Đào")]), 0.8, 0.75)


@pytest.mark.parametrize("kw", [{"name": None}, {"confidence": 0.79}, {"place_id": None}, {"match": 0.7}])
def test_not_done_when_any_place_weak(kw):
    assert not is_done(LLMExtraction(places=[_p(), _p(**kw)]), 0.8, 0.75)


def test_not_done_when_empty_or_more_places():
    assert not is_done(LLMExtraction(places=[]), 0.8, 0.75)
    assert not is_done(LLMExtraction(places=[_p()], may_have_more_places=True), 0.8, 0.75)


# --- điểm match ---
def test_match_ignores_diacritics_and_uses_address():
    p = Place(name="Ốc Oanh", district="Quận 4", city="TP.HCM")
    hi = places.match_score(p, "Oc Oanh", "534 Vĩnh Khánh, Quận 4, Thành phố Hồ Chí Minh")
    lo = places.match_score(p, "Phở Hòa", "Quận 3, Hà Nội")
    assert hi >= 0.75 > lo


def test_match_without_address_uses_name_only():
    assert places.match_score(Place(name="Ốc Oanh"), "Ốc Oanh", "Quận 4") == pytest.approx(1.0)
    assert places.match_score(Place(name="Ốc Oanh"), "Phở Hòa", "Quận 4") < 0.75


# --- parse output của model ---
def test_parse_fenced_json():
    ex = parse_llm('```json\n{"places":[{"name":"Bún bò Huế O Xuân","confidence":0.7}],'
                   '"may_have_more_places":false}\n```')
    assert ex.places[0].name == "Bún bò Huế O Xuân"


def test_parse_rejects_garbage():
    with pytest.raises(ValueError):
        parse_llm("xin lỗi, tôi không thấy quán nào")


# --- dừng sớm ở tầng 1 không gọi tầng 2 ---
def test_stops_at_tier1(monkeypatch, tmp_path):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    from app.core.config import get_settings
    get_settings.cache_clear()
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", lambda url: {"id": "1", "platform": "youtube"})
    monkeypatch.setattr(pipeline.fetch, "download_video",
                        lambda *a: (_ for _ in ()).throw(AssertionError("không được tải video")))
    monkeypatch.setattr(pipeline, "_extract", lambda *a, **k: (LLMExtraction(places=[_p()]), 0.0001))
    monkeypatch.setattr(pipeline.places, "resolve", lambda p, r: p)
    out = pipeline.run_tiers("https://youtu.be/x")
    assert out.extraction.stopped_at_tier == 1 and out.status == "done"


# --- tầng 2 lỗi (vd OpenRouter 402) vẫn giữ kết quả tầng 1 ---
def test_tier2_failure_keeps_tier1_result(monkeypatch, tmp_path):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("TMP_DIR", str(tmp_path / "tmp"))
    from app.core.config import get_settings
    get_settings.cache_clear()
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", lambda url: {"id": "1", "platform": "tiktok"})
    monkeypatch.setattr(pipeline.fetch, "download_audio", lambda *a: tmp_path / "v.mp4")
    monkeypatch.setattr(pipeline.fetch, "extract_audio", lambda *a: tmp_path / "a.mp3")

    def boom(*a, **k):
        raise RuntimeError("402 Payment Required")
    monkeypatch.setattr(pipeline.openrouter, "transcribe", boom)
    weak = LLMExtraction(places=[_p(confidence=0.5)])
    monkeypatch.setattr(pipeline, "_extract", lambda *a, **k: (weak, 0.0001))
    monkeypatch.setattr(pipeline.places, "resolve", lambda p, r: p)

    out = pipeline.run_tiers("https://tiktok.com/x")
    assert out.status == "partial"
    assert out.extraction.stopped_at_tier == 1
    assert out.extraction.places[0].name == "Ốc Oanh"
    assert out.extraction.needs_review
    assert "Tầng 2" in out.error and "402" in out.error


# --- resolver tắt: dừng sớm chỉ cần tên + confidence ---
def test_done_without_resolver():
    ex = LLMExtraction(places=[_p(place_id=None, match=None)])
    assert not is_done(ex, 0.8, 0.75)
    assert is_done(ex, 0.8, 0.75, require_place=False)


# --- địa chỉ: không có place_id thì phải có địa chỉ mới coi là xong ---
def test_done_requires_address_when_asked():
    ex = LLMExtraction(places=[_p(place_id=None, match=None)])
    assert is_done(ex, 0.8, 0.75, require_place=False)
    assert not is_done(ex, 0.8, 0.75, require_place=False, require_address=True)
    assert not is_done(LLMExtraction(places=[_p(place_id=None, match=None, address="  ")]), 0.8, 0.75, False, True)
    assert is_done(LLMExtraction(places=[_p(place_id=None, match=None, address="15C Lê Thánh Tôn")]), 0.8, 0.75, False, True)
    # có place_id đã khớp thì không đòi địa chỉ
    assert is_done(LLMExtraction(places=[_p()]), 0.8, 0.75, require_place=True, require_address=True)


# --- câu Whisper bịa ở đoạn không có lời ---
@pytest.mark.parametrize("raw,clean", [
    ("Hãy subscribe cho kênh Ghiền Mì Gõ Để không bỏ lỡ những video hấp dẫn", ""),
    ("Hãy subscribe cho kênh La La School Để không bỏ lỡ những video hấp dẫn. Hãy subscribe cho kênh Ghiền Mì Gõ "
     "Để không bỏ lỡ những video hấp dẫn", ""),
    ("Quán này ngon lắm. Hãy subscribe cho kênh Ghiền Mì Gõ Để không bỏ lỡ những video hấp dẫn", "Quán này ngon lắm."),
    ("Mì giá 50k nha  Hãy đăng ký cho kênh ABC để không bỏ lỡ những video hấp dẫn!", "Mì giá 50k nha"),
    ("Hãy subscribe cho kênh của quán", "Hãy subscribe cho kênh của quán"),   # không phải câu bịa quen thuộc
    ("", ""),
])
def test_clean_transcript(raw, clean):
    assert pipeline.clean_transcript(raw) == clean


# --- món: bỏ điểm chấm ghi nhầm vào chỗ giá, giữ giá thật ---
def test_clean_dishes_drops_scores_and_duplicates():
    got = pipeline.clean_dishes(["Mì ramen miso cay - 8.5/10", "Xiên nướng (7,5/10)", "Mì Jajang Bò Băm - 50k",
                                 "mì jajang bò băm - 50k", "Vé 169k", "", "Cơm lươn: 8/10"])
    assert got == ["Mì ramen miso cay", "Xiên nướng", "Mì Jajang Bò Băm - 50k", "Vé 169k", "Cơm lươn"]


def test_parse_llm_cleans_dishes():
    ex = parse_llm('{"places":[{"name":"A","dishes":["Mì - 8.5/10","Mì - 50k"]}]}')
    assert ex.places[0].dishes == ["Mì", "Mì - 50k"]


# --- cùng video_key đã xử lý → tái sử dụng, không gọi model ---
def test_reuses_result_for_same_video(monkeypatch, tmp_path):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    from app.core.config import get_settings
    get_settings.cache_clear()
    from app.core import db
    from app.extraction.schema import Extraction
    db.init_db()
    old = jobs.create_job("https://vt.tiktok.com/abc")
    jobs.set_video_key(old, "tiktok:1")
    jobs.update_job(old, "done", result=Extraction(places=[_p()], stopped_at_tier=2, cost_usd=0.001))
    new = jobs.create_job("https://www.tiktok.com/@x/video/1")
    monkeypatch.setattr(pipeline.fetch, "fetch_metadata", lambda url: {"id": "1", "platform": "tiktok"})
    monkeypatch.setattr(pipeline, "_extract", lambda *a, **k: (_ for _ in ()).throw(AssertionError("không được gọi model")))
    out = pipeline.run_tiers("https://www.tiktok.com/@x/video/1", job_id=new)
    assert out.extraction.reused_from == old
    assert out.extraction.cost_usd == 0 and out.extraction.places[0].name == "Ốc Oanh"
