"""Lệnh `purge`: xoá chat cũ và video lỗi / thiếu thông tin, dry-run không đụng dữ liệu."""
import sys

import pytest

from app import cli
from app.accounts import users
from app.chat import service as chat
from app.core import db
from app.extraction import jobs
from app.extraction.schema import Extraction, Place
from app.places import library, shared

from .test_chat import PW, as_user, client, friends, group, make_friends, oc, people, save  # noqa: F401  (fixtures)


def count(table: str, where: str = "1=1") -> int:
    with db.connect() as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}").fetchone()[0]


def make_job(url: str, status: str = "done", places=None, needs_review: bool = False) -> str:
    jid = jobs.create_job(url)
    jobs.update_job(jid, status, result=Extraction(places=places if places is not None else [oc()],
                                                   needs_review=needs_review),
                    error="lỗi tầng 2" if status != "done" else None)
    return jid


def keep(user_id: int, url: str, jid: str) -> int:
    iid = library.add_to_library(user_id, url, jid)
    shared.sync_job(jid, resurrect=True)
    return iid


@pytest.fixture
def one_user():
    return users.create_user("anh", PW, "Anh")


# ---------- video ----------
def test_find_bad_picks_failed_and_review_but_not_good_or_running(one_user):
    good = make_job("https://youtu.be/good")
    failed = make_job("https://youtu.be/f1", "download_failed")
    partial = make_job("https://youtu.be/f2", "partial")
    errored = make_job("https://youtu.be/f3", "error")
    review = make_job("https://youtu.be/rv", needs_review=True)
    running = jobs.create_job("https://youtu.be/run")
    jobs.update_job(running, "running")

    bad = {j["id"]: j["reason"] for j in jobs.find_bad()}
    assert bad == {failed: "failed", partial: "failed", errored: "failed", review: "review"}
    assert good not in bad and running not in bad
    assert {j["id"] for j in jobs.find_bad(include_review=False)} == {failed, partial, errored}


def test_purge_removes_bad_video_and_its_places_but_keeps_good_ones(one_user):
    good = make_job("https://youtu.be/good", places=[oc("Quán Tốt", "1 Nguyễn Huệ, Quận 1")])
    bad = make_job("https://youtu.be/bad", "partial", places=[oc("Quán Thiếu", "9 Lê Lai, Quận 1")])
    keep(one_user.id, "https://youtu.be/good", good)
    keep(one_user.id, "https://youtu.be/bad", bad)
    bad_place = next(p for p in shared.list_places(one_user.id) if p["place"]["name"] == "Quán Thiếu")
    assert shared.set_rating(one_user.id, bad_place["id"], 5, "ngon")

    ids = [j["id"] for j in jobs.find_bad()]
    assert ids == [bad]
    lib = library.purge_jobs(ids)
    res = jobs.delete_jobs(ids)

    assert (lib["library_videos"], lib["places"], lib["places_rated"]) == (1, 1, 1) and res["jobs"] == 1
    assert [p["place"]["name"] for p in shared.list_places(one_user.id)] == ["Quán Tốt"]
    assert [i.job.id for i in library.list_library(one_user.id)] == [good]
    assert jobs.get_job(bad) is None and jobs.get_job(good) is not None


def test_place_with_another_good_video_survives(one_user):
    bad = make_job("https://youtu.be/bad", "partial", places=[oc()])
    good = make_job("https://youtu.be/good", places=[oc()])  # cùng quán, video khác
    keep(one_user.id, "https://youtu.be/bad", bad)
    keep(one_user.id, "https://youtu.be/good", good)
    assert len(shared.list_places(one_user.id)) == 1

    lib = library.purge_jobs([bad])
    assert lib["places"] == 0 and lib["library_videos"] == 1
    assert len(shared.list_places(one_user.id)) == 1


def test_dry_run_changes_nothing(one_user):
    bad = make_job("https://youtu.be/bad", "partial")
    keep(one_user.id, "https://youtu.be/bad", bad)
    before = (count("jobs"), count("user_videos"), count("user_places"), count("user_place_sources"))

    lib = library.purge_jobs([bad], dry_run=True)
    res = jobs.delete_jobs([bad], dry_run=True)
    assert lib["library_videos"] == 1 and lib["places"] == 1 and res["jobs"] == 1
    assert (count("jobs"), count("user_videos"), count("user_places"), count("user_place_sources")) == before


def test_running_jobs_are_never_deleted(one_user):
    running = jobs.create_job("https://youtu.be/run")
    jobs.update_job(running, "running")
    assert jobs.delete_jobs([running]) == {"jobs": 0, "videos": 0}
    assert jobs.get_job(running) is not None


def test_manual_places_are_untouched(one_user):
    bad = make_job("https://youtu.be/bad", "partial")
    keep(one_user.id, "https://youtu.be/bad", bad)
    manual = shared.create_manual(one_user.id, name="Quán tự thêm", address="5 Pasteur, Quận 1")
    library.purge_jobs([bad])
    assert [p["place"]["name"] for p in shared.list_places(one_user.id)] == ["Quán tự thêm"]
    assert manual


# ---------- chat ----------
def test_purge_all_chats(group, friends):
    a, cid = group
    a.post(f"/me/chats/{cid}/messages", json={"text": "xin chào"})
    assert count("messages") > 0 and count("conversations") == 1

    dry = chat.purge(dry_run=True)
    assert dry["conversations"] == 1 and dry["messages"] > 0 and count("conversations") == 1

    r = chat.purge()
    assert r["conversations"] == 1 and r["members"] == 3
    assert [count(t) for t in ("messages", "conversations", "conversation_members", "polls", "chat_links")] == [0] * 5
    assert a.get("/me/chats").json() == []


def test_purge_chats_before_date_keeps_conversations(group, friends):
    a, cid = group
    a.post(f"/me/chats/{cid}/messages", json={"text": "tin cũ"})
    with db.connect() as conn:
        conn.execute("UPDATE messages SET created_at='2026-01-01T00:00:00+00:00'")
        conn.commit()
    a.post(f"/me/chats/{cid}/messages", json={"text": "tin mới"})

    r = chat.purge("2026-06-01")
    assert r["conversations"] == 0 and r["messages"] >= 1
    texts = [m["text"] for m in a.get(f"/me/chats/{cid}/messages").json()["messages"] if m["kind"] == "text"]
    assert texts == ["tin mới"] and count("conversations") == 1


# ---------- CLI ----------
def run_cli(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["app.cli", "purge", *args])
    cli.main()


def test_cli_preview_then_apply(monkeypatch, capsys, tmp_path, one_user):
    bad = make_job("https://youtu.be/bad", "partial")
    keep(one_user.id, "https://youtu.be/bad", bad)

    run_cli(monkeypatch)  # không --apply: chỉ xem trước
    out = capsys.readouterr().out
    assert "XEM TRƯỚC" in out and "Chưa xoá gì" in out and count("jobs") == 1

    run_cli(monkeypatch, "--apply")
    out = capsys.readouterr().out
    assert "Đã sao lưu DB" in out and count("jobs") == 0 and count("user_videos") == 0
    assert list((tmp_path / "backups").glob("before-purge-*.db"))   # DB test nằm trong tmp_path


def test_cli_keep_review_and_scope_flags(monkeypatch, capsys, one_user):
    review = make_job("https://youtu.be/rv", needs_review=True)
    keep(one_user.id, "https://youtu.be/rv", review)
    run_cli(monkeypatch, "--videos", "--keep-review", "--apply")
    capsys.readouterr()
    assert jobs.get_job(review) is not None
    run_cli(monkeypatch, "--videos", "--apply")
    capsys.readouterr()
    assert jobs.get_job(review) is None

    with pytest.raises(SystemExit):
        run_cli(monkeypatch, "--videos", "--before", "2026-01-01")
    with pytest.raises(SystemExit):
        run_cli(monkeypatch, "--before", "hôm qua")
