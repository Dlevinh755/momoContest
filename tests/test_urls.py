import pytest

from app.core.urls import canonicalize, url_hash
from app.core import ratelimit

TT = "https://www.tiktok.com/@eatwithhoen_/video/7668255511246097684"


@pytest.mark.parametrize("a,b", [
    (TT + "?lang=vi-VN&q=qu%C3%A1n%20%C4%83n&t=1796134459572", TT),
    (TT + "/", "https://m.tiktok.com/@eatwithhoen_/video/7668255511246097684?is_from_webapp=1"),
    ("https://youtu.be/abc123?si=xyz", "https://www.youtube.com/watch?v=abc123&feature=share"),
    ("https://youtube.com/shorts/abc123", "https://m.youtube.com/watch?v=abc123"),
    ("https://www.facebook.com/watch?v=123&ref=sharing", "https://facebook.com/watch/?v=123"),
])
def test_same_video_same_hash(a, b):
    assert url_hash(a) == url_hash(b)


def test_different_videos_different_hash():
    assert url_hash("https://youtube.com/watch?v=a") != url_hash("https://youtube.com/watch?v=b")
    assert url_hash("https://www.facebook.com/watch?v=1") != url_hash("https://www.facebook.com/watch?v=2")


def test_canonical_form():
    assert canonicalize("youtu.be/abc") == "https://youtube.com/watch?v=abc"


# --- ô hỏi: nhận ra link để không gọi AI ---
@pytest.mark.parametrize("text,expected", [
    ("https://vt.tiktok.com/ZS123/", True),
    ("Xem video này hay lắm! https://www.youtube.com/shorts/abc nhé", True),
    ("youtu.be/abc", True),
    ("m.facebook.com/watch?v=1", True),
    ("https://shopee.vn/x", True),
    ("cafe sân vườn giá rẻ", False),
    ("quán ở tp.hcm/hà nội dưới 50k/người", False),
    ("quán nổi trên tiktok", False),
    ("nottiktok.com/x", False),
])
def test_has_link(text, expected):
    from app.core.urls import has_link
    assert has_link(text) is expected


def test_search_rejects_link_without_calling_ai(monkeypatch):
    from fastapi.testclient import TestClient
    from app import api
    from app.assistant import search
    from app.accounts import users
    ratelimit._hits.clear()
    users.create_user("nguoidung", "matkhau-123456")
    monkeypatch.setattr(search, "search", lambda *a: pytest.fail("không được tìm"))
    with TestClient(api.app) as c:
        c.post("/auth/login", json={"username": "nguoidung", "password": "matkhau-123456"})
        assert c.post("/me/search", json={"q": "https://vt.tiktok.com/ZS123/"}).status_code == 400
