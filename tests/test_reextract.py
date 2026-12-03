"""Chạy lại pipeline cho video cũ: gộp kết quả giữ nguyên chỉ số quán (để sao / bình luận không đổ nhầm quán)."""
import sys

import pytest

from app import cli
from app.accounts import users
from app.core import db
from app.core.config import get_settings
from app.extraction import jobs, pipeline, reextract
from app.extraction.schema import Extraction, Place
from app.places import library, shared

PW = "matkhau-day-du-123"


def P(name, addr=None, conf=0.6, **kw) -> Place:
    kw.setdefault("evidence", ["speech"])
    return Place(name=name, address=addr, confidence=conf, **kw)


# ---------- gộp kết quả ----------
def test_merge_keeps_old_indices_and_appends_new_places():
    old = [P("Hankook Korean Fast Food"), P("Khải Ký Mì Gia", "119 Vĩnh Viễn", 0.9)]
    new = [P("Khải Ký Mì Gia", "119 Vĩnh Viễn", 0.9, opening_hours="6:00-11:00"),     # thứ tự đảo
           P("Hancook Korean Fast Food", "263 Nguyễn Tri Phương", 0.95),             # tên sửa lại
           P("Cơm Tấm Nga", "746 Sư Vạn Hạnh", 0.85)]                                  # quán mới
    m = reextract.merge_places(old, new)
    assert [p.name for p in m] == ["Hancook Korean Fast Food", "Khải Ký Mì Gia", "Cơm Tấm Nga"]
    assert m[0].address == "263 Nguyễn Tri Phương" and m[1].opening_hours == "6:00-11:00"
    assert [p.name for p in old] == ["Hankook Korean Fast Food", "Khải Ký Mì Gia"]      # danh sách cũ không bị sửa


def test_merge_never_drops_old_places():
    old = [P("Quán Cũ Một", "1 A"), P("Quán Cũ Hai", "2 B")]
    m = reextract.merge_places(old, [P("Quán Hoàn Toàn Khác", "9 Z")])
    assert [p.name for p in m] == ["Quán Cũ Một", "Quán Cũ Hai", "Quán Hoàn Toàn Khác"]


def test_merge_keeps_old_identity_when_new_read_is_less_confident():
    old = [P("Sợi & Sốt - Mì Ý", "494/28 Hoà Hảo", 0.9)]
    new = [P("Sợi & Sốt - Mì Ý", "454/28 Hồ Hảo Hớn", 0.7, dishes=["Mì Ý sốt bò bằm - 29k"])]
    m = reextract.merge_places(old, new)
    assert m[0].address == "494/28 Hoà Hảo" and m[0].confidence == 0.9           # địa chỉ cũ chắc hơn
    assert m[0].dishes == ["Mì Ý sốt bò bằm - 29k"]                               # món + giá mới vẫn được lấy


def test_merge_empty_new_values_do_not_erase_old_ones():
    old = [P("Fukatsu", "407/4 Sư Vạn Hạnh", 0.9, opening_hours="11:00-21:30", dishes=["Udon - 75k"])]
    m = reextract.merge_places(old, [P("Fukatsu", None, 0.9)])
    assert m[0].address == "407/4 Sư Vạn Hạnh" and m[0].opening_hours == "11:00-21:30" and m[0].dishes == ["Udon - 75k"]


def test_merge_matches_branches_by_house_number():
    old = [P("Cơm Tấm Nga", "1 Lê Lợi"), P("Cơm Tấm Nga", "9 Trần Hưng Đạo")]
    new = [P("Cơm Tấm Nga", "9 Trần Hưng Đạo", 0.9), P("Cơm Tấm Nga", "1 Lê Lợi", 0.9)]
    m = reextract.merge_places(old, new)
    assert [p.address for p in m] == ["1 Lê Lợi", "9 Trần Hưng Đạo"]


def test_merge_ignores_unnamed_new_places():
    assert [p.name for p in reextract.merge_places([P("A B")], [P(None, "1 X"), P("A B", "2 Y", 0.9)])] == ["A B"]


# ---------- chạy lại một job ----------
@pytest.fixture
def lib(monkeypatch):
    user = users.create_user("anh", PW, "Anh")
    jid = jobs.create_job("https://www.tiktok.com/@a/video/1")
    old = Extraction(places=[P("Hankook Korean Fast Food", None, 0.6), P("Khải Ký Mì Gia", "119 Vĩnh Viễn", 0.9)],
                     needs_review=True, title="Video", thumbnail="t.jpg", platform="tiktok", transcript="cũ")
    jobs.update_job(jid, "done", result=old)
    library.add_to_library(user.id, "https://www.tiktok.com/@a/video/1", jid)
    shared.sync_job(jid, resurrect=True)
    ids = {e["place"]["name"]: e["id"] for e in shared.list_places(user.id, with_friends=False)}
    shared.set_rating(user.id, ids["Hankook Korean Fast Food"], 5, "ngon")
    return user, jid, ids


def _fake_run(monkeypatch, places, status="done", cost=0.002):
    calls = []

    def run_tiers(url, **kw):
        calls.append(kw)
        ex = Extraction(places=places, stopped_at_tier=3, cost_usd=cost, transcript="mới", title="Tiêu đề mới")
        return pipeline.RunOutput(extraction=ex, meta={"id": "1", "platform": "tiktok"}, status=status,
                                  error=None if status == "done" else "lỗi tải")

    monkeypatch.setattr(pipeline, "run_tiers", run_tiers)
    return calls


def test_reextract_updates_in_place_and_keeps_ratings(monkeypatch, lib):
    user, jid, ids = lib
    calls = _fake_run(monkeypatch, [P("Khải Ký Mì Gia", "119 Vĩnh Viễn", 0.9),
                                    P("Hancook Korean Fast Food", "263 Nguyễn Tri Phương", 0.95, evidence=["onscreen"]),
                                    P("Cơm Tấm Nga", "746 Sư Vạn Hạnh", 0.9, evidence=["onscreen"])])
    r = reextract.reextract_job(jid)
    assert r.ok and r.cost == 0.002 and calls == [{"job_id": jid, "fresh": True}]

    job = jobs.get_job(jid)
    assert [p.name for p in job.result.places] == ["Hancook Korean Fast Food", "Khải Ký Mì Gia", "Cơm Tấm Nga"]
    assert job.result.title == "Video" and job.result.thumbnail == "t.jpg"      # giữ tiêu đề / ảnh cũ
    assert not job.result.needs_review
    with db.connect() as conn:
        assert conn.execute("SELECT pipeline_version FROM jobs WHERE id=?", (jid,)).fetchone()[0] == pipeline.PIPELINE_VERSION

    entries = {e["id"]: e for e in shared.list_places(user.id, with_friends=False)}
    first = entries[ids["Hankook Korean Fast Food"]]                  # cùng user_place, giờ là Hancook, vẫn 5 sao
    assert first["place"]["name"] == "Hancook Korean Fast Food" and first["place"]["address"] == "263 Nguyễn Tri Phương"
    assert first["stars"] == 5 and first["comment"] == "ngon"
    assert len(entries) == 3 and any(e["place"]["name"] == "Cơm Tấm Nga" for e in entries.values())   # quán mới vào thư viện


def test_reextract_fills_the_shared_place_address(monkeypatch, lib):
    user, jid, ids = lib
    _fake_run(monkeypatch, [P("Hancook Korean Fast Food", "263 Nguyễn Tri Phương", 0.95), P("Khải Ký Mì Gia", "119 Vĩnh Viễn", 0.9)])
    with db.connect() as conn:
        assert conn.execute("SELECT address FROM shared_places WHERE name LIKE 'Hankook%'").fetchone()[0] is None
    reextract.reextract_job(jid)
    with db.connect() as conn:
        row = conn.execute("SELECT name, address, house_number FROM shared_places WHERE name LIKE 'Hankook%'").fetchone()
    assert row["address"] == "263 Nguyễn Tri Phương" and row["house_number"] == "263"


def test_reextract_does_not_overwrite_an_existing_shared_address(monkeypatch, lib):
    user, jid, _ = lib
    _fake_run(monkeypatch, [P("Khải Ký Mì Gia", "1 Lê Lợi", 0.99), P("Hankook Korean Fast Food", None)])
    reextract.reextract_job(jid)
    with db.connect() as conn:
        assert conn.execute("SELECT address FROM shared_places WHERE name LIKE 'Khải%'").fetchone()[0] == "119 Vĩnh Viễn"


@pytest.mark.parametrize("status,places", [("download_failed", [P("X Y", "1 A")]), ("done", [])])
def test_reextract_keeps_old_result_when_the_run_fails_or_finds_nothing(monkeypatch, lib, status, places):
    _, jid, _ = lib
    before = jobs.get_job(jid).result.model_dump()
    _fake_run(monkeypatch, places, status=status)
    r = reextract.reextract_job(jid)
    assert not r.ok
    assert jobs.get_job(jid).result.model_dump() == before
    with db.connect() as conn:
        assert conn.execute("SELECT pipeline_version FROM jobs WHERE id=?", (jid,)).fetchone()[0] == 0


def test_reextract_survives_an_exception(monkeypatch, lib):
    _, jid, _ = lib
    monkeypatch.setattr(pipeline, "run_tiers", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("402")))
    r = reextract.reextract_job(jid)
    assert not r.ok and "402" in r.note and jobs.get_job(jid).result.places[0].name == "Hankook Korean Fast Food"


def test_reextract_refuses_jobs_that_are_not_done():
    jid = jobs.create_job("https://youtu.be/x")
    jobs.update_job(jid, "running")
    assert not reextract.reextract_job(jid).ok


def test_new_jobs_record_the_pipeline_version(monkeypatch):
    jid = jobs.create_job("https://youtu.be/x")
    monkeypatch.setattr(pipeline, "run_tiers", lambda *a, **k: pipeline.RunOutput(
        extraction=Extraction(places=[P("A B", "1 C", 0.9)])))
    pipeline.run(jid, "https://youtu.be/x")
    with db.connect() as conn:
        assert conn.execute("SELECT pipeline_version FROM jobs WHERE id=?", (jid,)).fetchone()[0] == pipeline.PIPELINE_VERSION


# ---------- chọn video cần chạy lại ----------
def _job(url, places, needs_review=False, status="done", version=0):
    jid = jobs.create_job(url)
    jobs.update_job(jid, status, result=Extraction(places=places, needs_review=needs_review), version=version)
    return jid


def test_find_stale_filters():
    review = _job("https://youtu.be/1", [P("A B", "1 X", 0.9)], needs_review=True)
    noaddr = _job("https://youtu.be/2", [P("C D", None, 0.9)])
    good = _job("https://youtu.be/3", [P("E F", "2 Y", 0.9)])
    current = _job("https://youtu.be/4", [P("G H", None)], needs_review=True, version=pipeline.PIPELINE_VERSION)
    failed = _job("https://youtu.be/5", [P("I J", None)], status="partial")
    empty = _job("https://youtu.be/6", [], needs_review=True)
    v = pipeline.PIPELINE_VERSION

    assert {j["id"] for j in jobs.find_stale(v, "fix")} == {review, noaddr}
    assert {j["id"] for j in jobs.find_stale(v, "review")} == {review}
    assert {j["id"] for j in jobs.find_stale(v, "noaddr")} == {noaddr}
    assert {j["id"] for j in jobs.find_stale(v, "all")} == {review, noaddr, good}
    assert {j["id"] for j in jobs.find_stale(v, "all", [good])} == {good}
    assert not {current, failed, empty} & {j["id"] for j in jobs.find_stale(v, "all")}


# ---------- CLI ----------
def _cli(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["app.cli", "reextract", *args])
    cli.main()


def test_cli_preview_changes_nothing(monkeypatch, capsys, lib):
    _, jid, _ = lib
    monkeypatch.setattr(reextract, "reextract_job", lambda *a: pytest.fail("không được chạy khi chưa --apply"))
    monkeypatch.setattr(db, "backup_to", lambda *a: pytest.fail("không được sao lưu khi chỉ xem trước"))
    _cli(monkeypatch)
    out = capsys.readouterr().out
    assert "XEM TRƯỚC" in out and "1 video cần chạy lại" in out and jid in out and "Chưa chạy gì" in out


def test_cli_apply_runs_backs_up_and_stops_at_max_cost(monkeypatch, capsys, tmp_path, lib):
    _, jid, _ = lib
    for i in range(3):
        _job(f"https://youtu.be/s{i}", [P(f"Quán Số {i}", None, 0.9)])
    monkeypatch.setenv("MAX_CONCURRENT_JOBS", "1")
    get_settings.cache_clear()
    backups, ran = [], []
    monkeypatch.setattr(db, "backup_to", lambda p: backups.append(p) or p)
    monkeypatch.setattr(reextract, "reextract_job",
                        lambda j: ran.append(j) or reextract.Outcome(j, True, [], [], cost=0.3))
    _cli(monkeypatch, "--apply", "--max-cost", "0.5")
    out = capsys.readouterr().out
    assert len(backups) == 1 and "before-reextract" in backups[0]
    assert len(ran) == 2 and "Dừng" in out                 # 0.3 + 0.3 ≥ 0.5 nên không chạy video thứ ba
