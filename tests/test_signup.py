import re

import pytest
from fastapi.testclient import TestClient

from app import api
from app.accounts import users
from app.core import appsettings, budget, db, mailer, ratelimit
from app.core.config import get_settings
from app.extraction import jobs, pipeline
from app.extraction.schema import Extraction, Place
from app.places import shared

PW = "matkhau-day-du-123"


@pytest.fixture
def client(monkeypatch):
    ratelimit._hits.clear()
    mailer.outbox.clear()
    monkeypatch.setattr(pipeline, "run", lambda jid, url: jobs.update_job(
        jid, "done", result=Extraction(places=[Place(name="Ốc Oanh", address="534 Vĩnh Khánh, Quận 4",
                                                     district="Quận 4", confidence=0.9)])))
    users.create_user("admin", "admin-matkhau-123", is_admin=True)
    with TestClient(api.app) as c:
        yield c


def login(c, ident, pw=PW):
    return c.post("/auth/login", json={"username": ident, "password": pw})


def signup(c, **kw):
    body = {"email": "mai@example.com", "username": "mai", "password": PW, "accept_terms": True, **kw}
    return c.post("/auth/signup", json=body)


def token_from_mail(param: str) -> str:
    return re.search(rf"[?&]{param}=([\w-]+)", mailer.outbox[-1].body).group(1)


def open_signup(c):
    login(c, "admin", "admin-matkhau-123")
    assert c.put("/admin/signup", json={"open": True}).status_code == 200
    c.post("/auth/logout")


# ---------- đăng ký ----------
def test_signup_closed_by_default(client):
    assert client.get("/auth/signup-status").json() == {"open": False, "mode": "closed"}
    assert signup(client).status_code == 403


def test_signup_flow_and_ai_gate(client):
    open_signup(client)
    assert client.get("/auth/signup-status").json() == {"open": True, "mode": "open"}
    r = signup(client)
    assert r.status_code == 201 and "httponly" in r.headers["set-cookie"].lower()
    me = client.get("/auth/me").json()
    assert me["email"] == "mai@example.com" and me["email_verified"] is False and me["source"] == "signup"
    assert len(mailer.outbox) == 1 and mailer.outbox[0].to == "mai@example.com"

    # chưa xác minh: không dùng được AI
    assert client.post("/extract", json={"url": "https://youtu.be/a"}).status_code == 403
    assert client.post("/me/search", json={"q": "quán ốc"}).status_code == 403
    assert client.get("/me/videos").status_code == 200  # xem thư viện vẫn được

    assert client.post("/auth/verify", json={"token": "sai"}).status_code == 400
    tok = token_from_mail("verify")
    assert client.post("/auth/verify", json={"token": tok}).status_code == 204
    assert client.post("/auth/verify", json={"token": tok}).status_code == 400  # dùng một lần
    assert client.get("/auth/me").json()["email_verified"] is True
    assert client.post("/extract", json={"url": "https://youtu.be/a"}).status_code == 202


def test_signup_validation(client, monkeypatch):
    monkeypatch.setenv("SIGNUP_PER_IP_PER_HOUR", "50")  # mọi lần thử đều tính vào giới hạn IP, kể cả bị từ chối
    get_settings.cache_clear()
    open_signup(client)
    assert signup(client, accept_terms=False).status_code == 400
    assert signup(client, email="khong-phai-email").status_code == 400
    assert signup(client, username="a b").status_code == 400
    assert signup(client, password="ngan").status_code == 400
    assert signup(client).status_code == 201
    client.post("/auth/logout")
    assert signup(client, username="khac").status_code == 400                      # email trùng
    assert signup(client, email="khac@example.com").status_code == 400            # username trùng
    assert signup(client, email="MAI@EXAMPLE.COM", username="khac").status_code == 400  # email không phân biệt hoa thường


def test_signup_ip_rate_limit(client, monkeypatch):
    monkeypatch.setenv("SIGNUP_PER_IP_PER_HOUR", "2")
    get_settings.cache_clear()
    open_signup(client)
    assert signup(client, email="a1@example.com", username="user1").status_code == 201
    client.post("/auth/logout")
    assert signup(client, email="a2@example.com", username="user2").status_code == 201
    client.post("/auth/logout")
    assert signup(client, email="a3@example.com", username="user3").status_code == 429


def test_login_with_email_or_username(client):
    open_signup(client)
    signup(client)
    client.post("/auth/logout")
    assert login(client, "mai").status_code == 200
    client.post("/auth/logout")
    assert login(client, "Mai@Example.com").status_code == 200
    assert login(client, "mai@example.com", "sai-mat-khau").status_code == 401


def test_resend_verification(client):
    open_signup(client)
    signup(client)
    assert client.post("/auth/resend-verification").status_code == 204
    assert len(mailer.outbox) == 2
    old, new = (re.search(r"verify=([\w-]+)", m.body).group(1) for m in mailer.outbox)
    assert client.post("/auth/verify", json={"token": old}).status_code == 400  # token cũ bị vô hiệu
    assert client.post("/auth/verify", json={"token": new}).status_code == 204
    assert client.post("/auth/resend-verification").status_code == 204          # đã xác minh: không gửi thêm
    assert len(mailer.outbox) == 2


# ---------- hạn mức tài khoản mới ----------
def test_new_account_has_lower_daily_limit(client, monkeypatch):
    monkeypatch.setenv("NEW_USER_DAILY_VIDEOS", "1")
    get_settings.cache_clear()
    open_signup(client)
    signup(client)
    client.post("/auth/verify", json={"token": token_from_mail("verify")})
    assert client.post("/extract", json={"url": "https://youtu.be/a"}).status_code == 202
    assert client.post("/extract", json={"url": "https://youtu.be/b"}).status_code == 429
    assert client.post("/extract", json={"url": "https://youtu.be/a"}).status_code == 202  # đã có kết quả: không tính


def test_admin_created_users_are_trusted(client):
    u = users.create_user("cuoi", PW)  # CLI/admin tạo: không cần email
    assert u.can_use_ai and not u.is_new


# ---------- quên / đặt lại mật khẩu ----------
def test_forgot_and_reset_password(client):
    open_signup(client)
    signup(client)
    client.post("/auth/logout")
    mailer.outbox.clear()
    assert client.post("/auth/forgot-password", json={"email": "nobody@example.com"}).status_code == 204
    assert mailer.outbox == []  # không lộ email có tồn tại hay không
    assert client.post("/auth/forgot-password", json={"email": "mai@example.com"}).status_code == 204
    tok = token_from_mail("reset")
    assert client.post("/auth/reset-password", json={"token": tok, "password": "ngan"}).status_code == 400
    assert client.post("/auth/reset-password", json={"token": tok, "password": "mat-khau-moi-456"}).status_code == 204
    assert client.post("/auth/reset-password", json={"token": tok, "password": "lai-lan-nua-789"}).status_code == 400
    assert login(client, "mai", PW).status_code == 401
    assert login(client, "mai", "mat-khau-moi-456").status_code == 200
    assert client.get("/auth/me").json()["email_verified"] is True  # đặt lại qua email = chứng minh sở hữu email


def test_reset_logs_out_other_sessions(client):
    open_signup(client)
    signup(client)
    other = TestClient(api.app)
    assert login(other, "mai").status_code == 200
    client.post("/auth/forgot-password", json={"email": "mai@example.com"})
    client.post("/auth/reset-password", json={"token": token_from_mail("reset"), "password": "mat-khau-moi-456"})
    assert other.get("/auth/me").status_code == 401


# ---------- xuất / xoá dữ liệu ----------
def _signed_up_user_with_data(client):
    open_signup(client)
    signup(client)
    client.post("/auth/verify", json={"token": token_from_mail("verify")})
    client.post("/extract", json={"url": "https://youtu.be/a"})
    pid = client.get("/me/places").json()[0]["id"]
    client.put(f"/me/places/{pid}/rating", json={"stars": 4, "comment": "ngon"})


def test_export_data(client):
    _signed_up_user_with_data(client)
    r = client.get("/me/export")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    data = r.json()
    assert data["account"]["email"] == "mai@example.com"
    assert data["videos"][0]["url"] == "https://youtu.be/a"
    assert data["places"][0]["name"] == "Ốc Oanh" and data["places"][0]["stars"] == 4
    assert any(e["type"] == "video_submitted" for e in data["events"])
    assert "password_hash" not in str(data)


def test_delete_account_removes_personal_data(client):
    _signed_up_user_with_data(client)
    uid = client.get("/auth/me").json()["id"]
    assert client.request("DELETE", "/me/account", json={"password": "sai"}).status_code == 403
    assert client.request("DELETE", "/me/account", json={"password": PW}).status_code == 204
    assert client.get("/auth/me").status_code == 401
    assert login(client, "mai").status_code == 401
    with db.connect() as conn:
        for table in ("user_videos", "user_places", "user_events", "sessions", "user_tokens"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE user_id=?", (uid,)).fetchone()[0] == 0, table
        assert conn.execute("SELECT COUNT(*) FROM user_place_sources WHERE user_place_id NOT IN "
                            "(SELECT id FROM user_places)").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM shared_places").fetchone()[0] == 1  # quán dùng chung giữ lại
    # email được dùng lại để đăng ký mới
    assert signup(client).status_code == 201


def test_cannot_delete_last_admin(client):
    login(client, "admin", "admin-matkhau-123")
    assert client.request("DELETE", "/me/account", json={"password": "admin-matkhau-123"}).status_code == 409


# ---------- quản trị ----------
def test_admin_endpoints_require_admin(client):
    users.create_user("thuong", PW)
    login(client, "thuong")
    for method, path in (("get", "/admin/overview"), ("get", "/admin/users"), ("put", "/admin/signup")):
        r = getattr(client, method)(path, **({"json": {"open": True}} if method == "put" else {}))
        assert r.status_code == 403, path
    client.post("/auth/logout")
    assert client.get("/admin/overview").status_code == 401


def test_admin_overview_spend_and_signup_toggle(client):
    budget.log_call("j1", "text", "m", 1, 0.25, 10)
    budget.log_call("j1", "asr", "m", 2, 0.5, 10)
    login(client, "admin", "admin-matkhau-123")
    o = client.get("/admin/overview").json()
    assert o["spend"]["today"] == pytest.approx(0.75) and o["spend"]["total"] == pytest.approx(0.75)
    assert {k["kind"]: k["cost"] for k in o["spend"]["by_kind"]} == {"text": 0.25, "asr": 0.5}
    assert o["spend"]["daily"][0]["calls"] == 2
    assert o["signup_open"] is False and o["user_limits"]["new_videos"] == get_settings().new_user_daily_videos
    client.put("/admin/signup", json={"open": True})
    assert client.get("/admin/overview").json()["signup_open"] is True
    assert appsettings.signup_enabled() is True
    client.put("/admin/signup", json={"open": False})
    assert client.get("/auth/signup-status").json() == {"open": False, "mode": "closed"}


def test_admin_creates_and_manages_users(client):
    login(client, "admin", "admin-matkhau-123")
    r = client.post("/admin/users", json={"username": "admin2", "password": PW, "is_admin": True})
    assert r.status_code == 201 and r.json()["is_admin"] is True
    assert client.post("/admin/users", json={"username": "admin2", "password": PW}).status_code == 400
    listing = client.get("/admin/users").json()
    assert {u["username"] for u in listing} == {"admin", "admin2"} and "password_hash" not in str(listing)
    uid = next(u["id"] for u in listing if u["username"] == "admin2")

    other = TestClient(api.app)
    assert login(other, "admin2").status_code == 200
    assert client.patch(f"/admin/users/{uid}", json={"disabled": True}).status_code == 204
    assert other.get("/auth/me").status_code == 401           # khoá thì phiên cũ bị huỷ
    assert login(other, "admin2").status_code == 401
    assert client.patch(f"/admin/users/{uid}", json={"disabled": False}).status_code == 204
    assert login(other, "admin2").status_code == 200

    me = client.get("/auth/me").json()["id"]
    assert client.patch(f"/admin/users/{me}", json={"disabled": True}).status_code == 400
    assert client.patch(f"/admin/users/{me}", json={"is_admin": False}).status_code == 400
    assert client.patch("/admin/users/9999", json={"disabled": True}).status_code == 404


def test_places_survive_account_deletion_of_other_user(client):
    """Xoá tài khoản này không được làm mất quán đã lưu của người khác cùng lưu một video."""
    _signed_up_user_with_data(client)
    client.post("/auth/logout")
    users.create_user("khac", PW)
    login(client, "khac")
    client.post("/extract", json={"url": "https://youtu.be/a"})
    other_places = client.get("/me/places").json()
    client.post("/auth/logout")
    login(client, "mai")
    client.request("DELETE", "/me/account", json={"password": PW})
    login(client, "khac")
    assert client.get("/me/places").json() == other_places
    assert shared.list_places(users.authenticate("khac", PW).id)
