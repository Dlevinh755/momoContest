"""Tải video trên máy Windows có card mạng ảo: libcurl (c-ares) đọc DNS giả "fec0:0:0:ffff::1" của chúng và báo
"Resolving timed out" ngẫu nhiên, dù trình duyệt vẫn vào mạng được. CURL_DNS_SERVERS ép curl_cffi dùng DNS chỉ định.
(DNS thật không test được trong pytest; ở đây khoá lại việc tuỳ chọn được áp dụng cho mọi kết nối curl_cffi mới.)"""
import pytest

curl = pytest.importorskip("curl_cffi.curl")
from curl_cffi.const import CurlOpt  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.extraction import fetch  # noqa: E402
from app.extraction.messages import friendly_error  # noqa: E402


@pytest.fixture
def recorder(monkeypatch):
    """Khôi phục Curl.__init__ sau test và ghi lại các lần setopt DNS (vẫn gọi setopt thật)."""
    monkeypatch.setattr(curl.Curl, "__init__", curl.Curl.__init__)
    calls, real = [], curl.Curl.setopt

    def setopt(self, option, value):
        if option == CurlOpt.DNS_SERVERS:
            calls.append(value)
        return real(self, option, value)
    monkeypatch.setattr(curl.Curl, "setopt", setopt)
    return calls


def test_empty_setting_leaves_curl_untouched(recorder):
    before = curl.Curl.__init__
    assert fetch.configure_curl_dns("") is False
    assert fetch.configure_curl_dns("  ,  ") is False
    assert curl.Curl.__init__ is before
    curl.Curl()
    assert recorder == []


def test_dns_servers_are_set_on_every_new_connection(recorder):
    assert fetch.configure_curl_dns(" 8.8.8.8 , 1.1.1.1 ") is True
    curl.Curl()
    curl.Curl()
    assert recorder == ["8.8.8.8,1.1.1.1"] * 2


def test_configuring_twice_does_not_stack_wrappers(recorder):
    fetch.configure_curl_dns("8.8.8.8")
    fetch.configure_curl_dns("1.1.1.1")
    curl.Curl()
    assert recorder == ["1.1.1.1"]                 # một lần, theo cấu hình mới nhất


def test_setting_is_read_lazily_once(monkeypatch, recorder):
    monkeypatch.setenv("CURL_DNS_SERVERS", "9.9.9.9")
    get_settings.cache_clear()
    monkeypatch.setattr(fetch, "_curl_dns_checked", False)
    fetch._apply_curl_dns()
    monkeypatch.setenv("CURL_DNS_SERVERS", "4.4.4.4")
    get_settings.cache_clear()
    fetch._apply_curl_dns()                        # lần hai không đọc lại
    curl.Curl()
    assert recorder == ["9.9.9.9"]


def test_unsupported_setopt_does_not_break_connections(monkeypatch, recorder):
    def boom(self, option, value):
        raise RuntimeError("c-ares không có")
    fetch.configure_curl_dns("8.8.8.8")
    monkeypatch.setattr(curl.Curl, "setopt", boom)
    curl.Curl()                                    # không ném lỗi: giữ DNS hệ thống


@pytest.mark.parametrize("err", [
    "ERROR: [TikTok] 123: Unable to download webpage: Failed to perform, curl: (28) Resolving timed out after 20002 milliseconds.",
    "curl: (6) Could not resolve host: www.tiktok.com",
    "<urlopen error [Errno 11001] getaddrinfo failed>",
    "Temporary failure in name resolution",
])
def test_dns_failure_is_not_blamed_on_the_video(err):
    msg = friendly_error("download_failed", err)
    assert "DNS" in msg and "không phải do video" in msg
    assert "riêng tư" not in msg
    assert "curl" not in msg and "Resolving" not in msg   # không lộ lỗi thô


def test_other_download_failures_keep_old_message():
    assert "riêng tư" in friendly_error("download_failed", "ERROR: [TikTok] Video unavailable")
