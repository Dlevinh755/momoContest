from fastapi.testclient import TestClient


def test_extract_job_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("API_KEY", "k")
    from app.config import get_settings
    get_settings.cache_clear()
    from app import pipeline
    from app.schema import Extraction
    from app import db
    monkeypatch.setattr(pipeline, "run", lambda jid, url: db.update_job(jid, "done", result=Extraction()))
    from app.api import app
    with TestClient(app) as c:
        h = {"X-API-Key": "k"}
        r = c.post("/extract", json={"url": "https://youtu.be/x"}, headers=h)
        assert r.status_code == 202
        job = c.get(f"/jobs/{r.json()['job_id']}", headers=h).json()
        assert job["status"] == "done"
        # lần 2 dùng cache
        assert c.post("/extract", json={"url": "https://youtu.be/x"}, headers=h).json()["cached"]


def test_auth_and_rate_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("API_KEY", "k")
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "2")
    from app.config import get_settings
    get_settings.cache_clear()
    from app import api
    api._hits.clear()
    from fastapi.testclient import TestClient
    with TestClient(api.app) as c:
        assert c.get("/jobs/x").status_code == 401
        assert c.get("/jobs/x", headers={"X-API-Key": "sai"}).status_code == 401
        h = {"X-API-Key": "k"}
        assert c.get("/jobs/x", headers=h).status_code == 404
        assert c.get("/jobs/x", headers=h).status_code == 404
        assert c.get("/jobs/x", headers=h).status_code == 429
        assert c.get("/health").status_code == 200
