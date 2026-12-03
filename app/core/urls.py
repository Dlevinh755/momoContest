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


# Facebook / Messenger bọc link ngoài trong trang chuyển tiếp (https://l.facebook.com/l.php?u=<link thật>&fbclid=...).
# Link thật nằm ở tham số `u`: bóc ra trước khi nhận diện, nếu không nó bị coi là một video Facebook.
_WRAPPER_HOSTS = {"l.facebook.com", "lm.facebook.com", "l.instagram.com", "l.messenger.com"}
_FB_HOSTS = {"facebook.com", "www.facebook.com", "m.facebook.com"}


def unwrap(url: str) -> str:
    """Bóc link chuyển tiếp của Facebook/Messenger/Instagram (tối đa 3 lớp). Link khác trả nguyên. Giữ khớp với `unwrap` ở frontend/src/link.js."""
    cur = url.strip()
    for _ in range(3):
        try:
            parts = urlsplit(cur if re.match(r"^https?://", cur, re.I) else "https://" + cur)
        except ValueError:
            return cur
        host = (parts.hostname or "").lower()
        if host in _WRAPPER_HOSTS or (host in _FB_HOSTS and parts.path == "/l.php"):
            target = (parse_qs(parts.query).get("u") or [""])[0]
            if re.match(r"^https?://", target, re.I):
                cur = target
                continue
        return cur
    return cur


def canonicalize(url: str) -> str:
    u = unwrap(url)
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


# (kèm link Google Maps rút gọn: câu hỏi chứa link Maps cũng không được gửi cho AI tìm kiếm)
_VIDEO_HOSTS = r"tiktok\.com|youtube\.com|youtu\.be|facebook\.com|fb\.watch|fb\.com|maps\.app\.goo\.gl|share\.google"
_LINK = re.compile(rf"https?://\S+|(?<![\w.-])(?:[\w-]+\.)*(?:{_VIDEO_HOSTS})/\S+", re.I)

# Tách link trong một đoạn chat: giữ khớp với LINK trong frontend/src/link.js
_FIND = re.compile(rf"https?://[^\s\"'<>]+|(?<![\w.-])(?:[\w-]+\.)*(?:{_VIDEO_HOSTS})/[^\s\"'<>]+", re.I)

# Nền tảng được hỗ trợ: giữ khớp với HOSTS trong frontend/src/link.js
_PLATFORM_HOSTS = {
    "tiktok": ("tiktok.com",),
    "youtube": ("youtube.com", "youtu.be"),
    "facebook": ("facebook.com", "fb.watch", "fb.com"),
}


def has_link(text: str) -> bool:
    """Câu gửi vào ô hỏi có chứa link không (cùng quy tắc với frontend/src/link.js)."""
    return bool(_LINK.search(text))


def find_links(text: str) -> list[str]:
    """Các link trong đoạn chat, theo thứ tự xuất hiện, bỏ trùng và bỏ dấu câu dính ở cuối (cùng quy tắc readInput ở frontend)."""
    out: list[str] = []
    for m in _FIND.finditer(text or ""):
        u = unwrap(re.sub(r"[),.!?;:\]]+$", "", m.group(0)))
        if u and u not in out:
            out.append(u)
    return out


def platform_of(url: str) -> str | None:
    """'tiktok' | 'youtube' | 'facebook' nếu là link video của nền tảng được hỗ trợ, ngược lại None.
    Trang chủ (không có đường dẫn) không phải video."""
    u = unwrap(url)
    if not re.match(r"^https?://", u, re.I):
        u = "https://" + u
    try:
        parts = urlsplit(u)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if (parts.path or "/") == "/" and not parts.query:
        return None
    for name, hosts in _PLATFORM_HOSTS.items():
        if any(host == h or host.endswith("." + h) for h in hosts):
            return name
    return None


def url_hash(url: str) -> str:
    return hashlib.sha256(canonicalize(url).encode()).hexdigest()


def video_key(meta: dict) -> str | None:
    if meta.get("platform") and meta.get("id"):
        return f"{meta['platform']}:{meta['id']}"
    return None
