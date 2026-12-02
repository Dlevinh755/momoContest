import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import api
from app.extraction import jobs
from app.core import ratelimit
from app.core import db
from app.accounts import users
from app.core.config import Settings, get_settings


def test_bootstrap_admin_from_env(monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAME", "chuquan")
    monkeypatch.setenv("ADMIN_PASSWORD", "matkhau-rat-dai-123")
    get_settings.cache_clear()
    ratelimit._hits.clear()
    with TestClient(api.app) as c:
        r = c.post("/auth/login", json={"username": "chuquan", "password": "matkhau-rat-dai-123"})
        assert r.status_code == 200 and r.json()["is_admin"]
    # Lần khởi động sau không tạo trùng / không đổi mật khẩu
    with TestClient(api.app):
        pass
    assert len(users.list_users()) == 1


def test_backup_admin_only(tmp_path):
    ratelimit._hits.clear()
    users.create_user("quantri", "matkhau-123456", is_admin=True)
    users.create_user("thuong", "matkhau-123456")
    jobs.create_job("https://youtu.be/x")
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
    jobs.create_job("https://youtu.be/y")
    p = db.backup_to(str(tmp_path / "sub" / "x.db"))
    assert sqlite3.connect(p).execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


# ---------- dữ liệu phải nằm trong volume của Railway ----------
@pytest.mark.parametrize("db_path,mount,expected", [
    ("/data/momo.db", "/data", "/data/momo.db"),
    ("/data/momo.db", "/app/data", "/app/data/momo.db"),  # mount path đặt lệch
    ("momo.db", "/data", "/data/momo.db"),                # DB_PATH bị ghi đè
    ("/database/x.db", "/data", "/data/momo.db"),         # tên giống đầu nhưng khác thư mục
    ("/data/momo.db", "", "/data/momo.db"),
])
def test_db_is_always_inside_volume(db_path, mount, expected):
    assert Settings(db_path=db_path, railway_volume_mount_path=mount).db_path == expected


@pytest.mark.parametrize("project,mount,mounted,expected", [
    ("", "", False, "local"),
    ("p1", "", False, "ephemeral"),
    ("p1", "/data", True, "persistent"),
    ("p1", "/data", False, "ephemeral"),
])
def test_storage_status(monkeypatch, project, mount, mounted, expected):
    monkeypatch.setattr(db, "get_settings", lambda: Settings(railway_project_id=project, railway_volume_mount_path=mount))
    monkeypatch.setattr("os.path.ismount", lambda p: mounted)
    assert db.storage() == expected


def test_health_reports_storage():
    with TestClient(api.app) as c:
        assert c.get("/health").json() == {"ok": True, "storage": "local"}
