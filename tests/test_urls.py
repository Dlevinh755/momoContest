import pytest

from app.urls import canonicalize, url_hash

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
