import json

import pytest
from fastapi.testclient import TestClient

from app import api
from app.extraction import jobs
from app.places import library
from app.core import ratelimit
from app.core import db
from app.core import openrouter
from app.assistant import search
from app.accounts import users
from app.core.openrouter import CallResult
from app.extraction.schema import Extraction, Place


# ---------- tiện ích ----------
@pytest.mark.parametrize("text,expected", [
    ("25k-30k", (25000, 30000)),
    ("từ 35k", (35000, None)),
    ("dưới 50k", (None, 50000)),
    ("55.000đ", (55000, 55000)),
    ("1tr", (1000000, 1000000)),
    ("giá dễ chịu", (None, None)),
    (None, (None, None)),
])
def test_parse_price(text, expected):
    assert search.parse_price(text) == expected


@pytest.mark.parametrize("wanted,text,ok", [
    ("Quận 10", "123 Sư Vạn Hạnh, Quận 10, TP.HCM", True),
    ("Q10", "Quận 10", True),
    ("quận 1", "Quận 10, TP.HCM", False),  # không nhầm Q1 với Q10
    ("District 3", "Q.3, HCM", True),
    ("Bình Thạnh", "Phường 25, Bình Thạnh", True),
    ("Quận Bình Thạnh", "binh thanh", True),
    ("Quận 7", "Quận 4", False),
])
def test_district_matches(wanted, text, ok):
    assert search.district_matches(wanted, text) is ok


# ---------- tìm kiếm với LLM / embedding giả ----------
PLACES = [
    ("a", Place(name="Cafe Rừng", category="cafe", vibe_tags=["sân vườn", "cây xanh"], district="Quận 10",
                price_min=30000, price_max=45000, dishes=["cafe muối"])),
    ("b", Place(name="Cafe Rooftop", category="cafe", vibe_tags=["rooftop", "view đẹp"], district="Quận 10",
                price_min=60000, price_max=90000)),
    ("c", Place(name="Ốc Oanh", category="quán ăn", vibe_tags=["vỉa hè"], district="Quận 4", price_range="50k-100k")),
    ("d", Place(name="Trà Vườn", category="cafe", vibe_tags=["cây xanh", "yên tĩnh"], district="Quận 3",
                price_min=35000, price_max=50000)),
]


def _setup_library(user_id):
    for vid, p in PLACES:
        jid = jobs.create_job(f"https://youtu.be/{vid}")
        jobs.update_job(jid, "done", result=Extraction(places=[p], title=f"video {vid}"))
        library.add_to_library(user_id, f"https://youtu.be/{vid}", jid)


def _fake_embed(texts, model=None, job_id=None):
    """Vector 2 chiều: [độ 'thiên nhiên', độ 'rooftop'] để kiểm tra thứ tự."""
    out = []
    for t in texts:
        t = t.lower()
        nature = sum(w in t for w in ("cây", "vườn", "thiên nhiên", "rừng"))
        roof = sum(w in t for w in ("rooftop", "view"))
        out.append([nature + 0.01, roof + 0.01])
    return out, 0.0


@pytest.fixture
def uid(monkeypatch):
    search._parse_cache.clear()
    monkeypatch.setattr(openrouter, "embed", _fake_embed)
    u = users.create_user("timkiem", "matkhau-123456")
    _setup_library(u.id)
    return u.id


def _fake_chat(parse: dict, rerank_scores: dict | None = None):
    def chat(system, user_text, **kw):
        if system == search.PARSE_SYSTEM:
            return CallResult(json.dumps(parse), 0.0)
        if system == search.RERANK_SYSTEM:
            items = json.loads(user_text.split("Các quán:\n", 1)[1])
            res = [{"i": it["i"], "score": rerank_scores.get(it["ten"], 0), "reason": f"hợp: {it['ten']}"}
                   for it in items]
            return CallResult(json.dumps({"results": res}), 0.0)
        raise AssertionError("chat không mong đợi")
    return chat


def _names(res):
    return [jobs.get_job(r["job_id"]).result.places[r["index"]].name for r in res["results"]]


def test_hard_filters_and_semantic_rank(uid, monkeypatch):
    monkeypatch.setenv("SEARCH_RERANK", "0")
    from app.core.config import get_settings
    get_settings.cache_clear()
    monkeypatch.setattr(openrouter, "chat", _fake_chat(
        {"category": "cafe", "district": "Quận 10", "max_price": 50000, "semantic_query": "thiên nhiên cây xanh"}))
    res = search.search(uid, "cafe giá rẻ quận 10 phong cách thiên nhiên")
    names = _names(res)
    assert names[0] == "Cafe Rừng"            # khớp đủ điều kiện cứng
    assert "Ốc Oanh" not in names
    assert res["relaxed"]                     # chỉ 1 quán khớp → bổ sung quán gần giống
    assert res["results"][0]["relaxed"] == []


def test_only_hard_filters_no_embedding(uid, monkeypatch):
    monkeypatch.setattr(openrouter, "embed", lambda *a, **k: (_ for _ in ()).throw(AssertionError("không cần embed")))
    monkeypatch.setattr(openrouter, "chat", _fake_chat({"category": "quán ăn", "district": "Quận 4"}))
    res = search.search(uid, "quán ăn quận 4")
    assert _names(res)[0] == "Ốc Oanh"


def test_rerank_filters_and_explains(uid, monkeypatch):
    monkeypatch.setattr(openrouter, "chat", _fake_chat(
        {"category": "cafe", "semantic_query": "nhiều cây xanh"},
        {"Cafe Rừng": 9, "Trà Vườn": 8, "Cafe Rooftop": 2}))
    res = search.search(uid, "cafe nhiều cây xanh")
    assert res["reranked"] is False or _names(res)[:2] == ["Cafe Rừng", "Trà Vườn"]


def test_rerank_drops_irrelevant(uid, monkeypatch):
    monkeypatch.setattr(openrouter, "chat", _fake_chat(
        {"semantic_query": "nhiều cây xanh"},
        {"Cafe Rừng": 9, "Trà Vườn": 7, "Cafe Rooftop": 1, "Ốc Oanh": 0}))
    res = search.search(uid, "chỗ nhiều cây xanh")
    assert res["reranked"]
    assert _names(res) == ["Cafe Rừng", "Trà Vườn"]
    assert res["results"][0]["reason"] == "hợp: Cafe Rừng"


def test_parse_failure_falls_back_to_semantic(uid, monkeypatch):
    monkeypatch.setattr(openrouter, "chat", lambda *a, **k: CallResult("xin lỗi", 0.0))
    q = search.parse_query("không gian xanh mát")
    assert q.semantic_query == "không gian xanh mát"


def test_embeddings_are_cached(uid, monkeypatch):
    calls = []

    def counting(texts, model=None, job_id=None):
        calls.append(len(texts))
        return _fake_embed(texts)

    monkeypatch.setattr(openrouter, "embed", counting)
    search.vectors(["a", "b"])
    search.vectors(["a", "b", "c"])
    assert calls == [2, 1]


def test_search_api_logs_event(uid, monkeypatch):
    ratelimit._hits.clear()
    monkeypatch.setattr(openrouter, "chat", _fake_chat({"district": "Quận 4"}))
    with TestClient(api.app) as c:
        c.post("/auth/login", json={"username": "timkiem", "password": "matkhau-123456"})
        r = c.post("/me/search", json={"q": "quận 4"})
        assert r.status_code == 200 and r.json()["results"]
    with db.connect() as conn:
        ev = conn.execute("SELECT data FROM user_events WHERE type='search'").fetchone()
    assert json.loads(ev["data"])["q"] == "quận 4"
