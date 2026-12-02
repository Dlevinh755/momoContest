"""Chuẩn hoá URL video và tạo hash để tái sử dụng kết quả đã xử lý.

Hai lớp nhận diện cùng một video:
1. url_hash  = sha256(URL đã chuẩn hoá): tra ngay khi nhận request, chưa tốn gì.
2. video_key = "<platform>:<id>" lấy từ metadata yt-dlp: bắt cả link rút gọn (vt.tiktok.com, fb.watch…).
"""
import hashlib
import re
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

# Tham số query thực sự xác định video; mọi tham số khác (lang, q, t, utm_*, si, feature…) bị bỏ
_KEEP_PARAMS = {"v", "story_fbid", "id", "fbid"}


def canonicalize(url: str) -> str:
    u = url.strip()
    if not re.match(r"^https?://", u, re.I):
        u = "https://" + u
    parts = urlsplit(u)
    host = (parts.hostname or "").lower()
    for prefix in ("www.", "m.", "mobile.", "web."):
        if host.startswith(prefix):
            host = host[len(prefix):]
    path = re.sub(r"/+$", "", parts.path) or "/"
    query = parse_qs(parts.query)

    # YouTube: youtu.be/ID, /shorts/ID, /embed/ID, /live/ID → youtube.com/watch?v=ID
    if host == "youtu.be":
        return f"https://youtube.com/watch?v={path.strip('/')}"
    if host.endswith("youtube.com"):
        m = re.match(r"^/(shorts|embed|live)/([\w-]+)", path)
        vid = m.group(2) if m else (query.get("v") or [None])[0]
        if vid:
            return f"https://youtube.com/watch?v={vid}"

    kept = {k: v[0] for k, v in sorted(query.items()) if k in _KEEP_PARAMS and v}
    return urlunsplit(("https", host, path, urlencode(kept), ""))


_VIDEO_HOSTS = r"tiktok\.com|youtube\.com|youtu\.be|facebook\.com|fb\.watch|fb\.com"
_LINK = re.compile(rf"https?://\S+|(?<![\w.-])(?:[\w-]+\.)*(?:{_VIDEO_HOSTS})/\S+", re.I)


def has_link(text: str) -> bool:
    """Câu gửi vào ô hỏi có chứa link không (cùng quy tắc với frontend/src/link.js)."""
    return bool(_LINK.search(text))


def url_hash(url: str) -> str:
    return hashlib.sha256(canonicalize(url).encode()).hexdigest()


def video_key(meta: dict) -> str | None:
    if meta.get("platform") and meta.get("id"):
        return f"{meta['platform']}:{meta['id']}"
    return None
