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
