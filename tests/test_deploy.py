import sqlite3

from fastapi.testclient import TestClient

from app import api, db, users
from app.config import get_settings


def test_bootstrap_admin_from_env(monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAME", "chuquan")
    monkeypatch.setenv("ADMIN_PASSWORD", "matkhau-rat-dai-123")
    get_settings.cache_clear()
    api._hits.clear()
    with TestClient(api.app) as c:
        r = c.post("/auth/login", json={"username": "chuquan", "password": "matkhau-rat-dai-123"})
        assert r.status_code == 200 and r.json()["is_admin"]
    # Lần khởi động sau không tạo trùng / không đổi mật khẩu
    with TestClient(api.app):
        pass
    assert len(users.list_users()) == 1


def test_backup_admin_only(tmp_path):
    api._hits.clear()
    users.create_user("quantri", "matkhau-123456", is_admin=True)
    users.create_user("thuong", "matkhau-123456")
    db.create_job("https://youtu.be/x")
    with TestClient(api.app) as c:
        assert c.get("/admin/backup").status_code == 401
        c.post("/auth/login", json={"username": "thuong", "password": "matkhau-123456"})
        assert c.get("/admin/backup").status_code == 403
        c.post("/auth/logout")
        c.post("/auth/login", json={"username": "quantri", "password": "matkhau-123456"})
        r = c.get("/admin/backup")
        assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    out = tmp_path / "b.db"
    out.write_bytes(r.content)
    n = sqlite3.connect(out).execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    assert n == 1


def test_backup_cli_helper(tmp_path):
    db.create_job("https://youtu.be/y")
    p = db.backup_to(str(tmp_path / "sub" / "x.db"))
    assert sqlite3.connect(p).execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
