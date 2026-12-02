import pytest
from fastapi.testclient import TestClient

from app import api
from app.extraction import jobs
from app.core import ratelimit
from app.core import db
from app.extraction import pipeline
from app.accounts import users
from app.extraction.schema import Extraction, Place


@pytest.fixture
def client(monkeypatch):
    ratelimit._hits.clear()
    # Pipeline giả: không gọi mạng
    monkeypatch.setattr(pipeline, "run", lambda jid, url: jobs.update_job(
        jid, "done", result=Extraction(places=[Place(name="Ốc Oanh", confidence=0.9)])))
    users.create_user("anh", "matkhau-an-123")
    users.create_user("binh", "matkhau-binh-123")
    with TestClient(api.app) as c:
        yield c


def login(c, u, p):
    return c.post("/auth/login", json={"username": u, "password": p})


def test_requires_login(client):
    assert client.get("/me/videos").status_code == 401
    assert client.post("/extract", json={"url": "https://youtu.be/a"}).status_code == 401


def test_wrong_password(client):
    assert login(client, "anh", "sai-mat-khau").status_code == 401
    assert login(client, "khong-co", "matkhau-an-123").status_code == 401


def test_login_library_and_privacy(client):
    r = login(client, "ANH", "matkhau-an-123")  # username không phân biệt hoa thường
    assert r.status_code == 200 and r.json()["username"] == "anh"
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert client.get("/auth/me").json()["username"] == "anh"

    job_id = client.post("/extract", json={"url": "https://youtu.be/a?si=x"}).json()["job_id"]
    lib = client.get("/me/videos").json()
    assert len(lib) == 1 and lib[0]["job"]["id"] == job_id
    assert client.get(f"/jobs/{job_id}").status_code == 200
    assert client.get("/jobs").status_code == 403  # danh sách toàn bộ chỉ cho admin

    # Gửi lại cùng video (link khác dạng) không tạo bản ghi trùng
    client.post("/extract", json={"url": "https://www.youtube.com/watch?v=a"})
    assert len(client.get("/me/videos").json()) == 1

    # User khác không thấy job của "anh", nhưng gửi cùng link thì dùng lại kết quả (cached)
    client.post("/auth/logout")
    assert client.get("/me/videos").status_code == 401
    login(client, "binh", "matkhau-binh-123")
    assert client.get(f"/jobs/{job_id}").status_code == 404
    assert client.get("/me/videos").json() == []
    r = client.post("/extract", json={"url": "https://youtu.be/a"}).json()
    assert r == {"job_id": job_id, "cached": True, "processing": False}
    assert client.get(f"/jobs/{job_id}").status_code == 200


def test_remove_note_and_events(client):
    login(client, "anh", "matkhau-an-123")
    job_id = client.post("/extract", json={"url": "https://youtu.be/b"}).json()["job_id"]
    item = client.get("/me/videos").json()[0]
    assert client.patch(f"/me/videos/{item['id']}", json={"note": "đi với team"}).status_code == 204
    assert client.get("/me/videos").json()[0]["note"] == "đi với team"
    assert client.post("/me/events", json={"type": "maps_opened", "job_id": job_id,
                                           "data": {"place": "Ốc Oanh"}}).status_code == 204
    assert client.post("/me/events", json={"type": "hack"}).status_code == 400
    assert client.delete(f"/me/videos/{item['id']}").status_code == 204
    assert client.get("/me/videos").json() == []
    assert client.get(f"/jobs/{job_id}").status_code == 404
    with db.connect() as conn:
        types = [r["type"] for r in conn.execute("SELECT type FROM user_events ORDER BY id")]
    assert types == ["login", "video_submitted", "note_updated", "maps_opened", "video_removed"]


def test_password_hash_and_session_revocation(client):
    stored = users.list_users()[0]
    assert "password_hash" not in stored  # không lộ hash khi liệt kê
    login(client, "anh", "matkhau-an-123")
    assert client.get("/auth/me").status_code == 200
    users.set_password("anh", "matkhau-moi-456")  # đổi mật khẩu → đăng xuất mọi thiết bị
    assert client.get("/auth/me").status_code == 401
    assert login(client, "anh", "matkhau-moi-456").status_code == 200


def test_create_user_validation():
    with pytest.raises(ValueError):
        users.create_user("a", "matkhau-123")
    with pytest.raises(ValueError):
        users.create_user("hop_le", "ngan")
