from fastapi.testclient import TestClient

from app import api
from app.accounts import users
from app.core import db
from app.extraction import jobs, pipeline, reextract
from app.extraction.schema import Extraction, Place


def _job(url, version=0):
    jid = jobs.create_job(url)
    jobs.update_job(jid, "done", Extraction(places=[Place(name="Quán A")], needs_review=True), version=version)
    return jid


def test_admin_reextract_auth_preview_and_batch(monkeypatch):
    admin = users.create_user("admin", "matkhau-admin-123", is_admin=True)
    users.create_user("user", "matkhau-user-123")
    ids = [_job(f"https://youtu.be/{i}") for i in range(3)]
    monkeypatch.setattr(pipeline, "PIPELINE_VERSION", 2)
    with TestClient(api.app) as c:
        assert c.get("/admin/reextract").status_code == 401
        c.post("/auth/login", json={"username": "user", "password": "matkhau-user-123"})
        assert c.get("/admin/reextract").status_code == 403
        c.post("/auth/logout")
        c.post("/auth/login", json={"username": "admin", "password": "matkhau-admin-123"})
        before = db.connect()
        count_before = before.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
        before.close()
        p = c.get("/admin/reextract?only=review&limit=2").json()
        assert p["count"] == 2 and p["estimated_cost_usd"] == 0.004
        assert db.connect().execute("SELECT COUNT(*) FROM calls").fetchone()[0] == count_before

        runs = []
        def fake(jid):
            runs.append(jid)
            return reextract.Outcome(jid, True, [Place(name="old")], [Place(name="new")], cost=0.3)
        monkeypatch.setattr(reextract, "reextract_job", fake)
        monkeypatch.setattr("app.admin.reextract_api.submit", lambda bid: __import__("app.admin.reextract_api", fromlist=["_run"])._run(bid))
        res = c.post("/admin/reextract", json={"job_ids": ids, "max_cost_usd": 0.5})
        assert res.status_code == 202
        state = c.get(f"/admin/reextract/{res.json()['batch_id']}").json()
        assert runs == ids[:2] and state["done"] == 2 and state["failed"] == 0
        assert state["spent_usd"] == 0.6 and len(state["items"]) == 2


def test_admin_reextract_rejects_job_reserved_by_another_batch(monkeypatch):
    users.create_user("admin", "matkhau-admin-123", is_admin=True)
    jid = _job("https://youtu.be/reserved")
    monkeypatch.setattr("app.admin.reextract_api.submit", lambda _: None)
    with TestClient(api.app) as c:
        c.post("/auth/login", json={"username": "admin", "password": "matkhau-admin-123"})
        assert c.post("/admin/reextract", json={"job_ids": [jid]}).status_code == 202
        assert c.post("/admin/reextract", json={"job_ids": [jid]}).status_code == 409
