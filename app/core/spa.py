"""Trang giao diện React kèm thẻ xem trước Open Graph — dùng cho các link chia sẻ (/l, /p, /g) để Zalo/Messenger
hiện được tên và mô tả. Giao diện vẫn là app React: server chỉ chèn thẻ <meta> vào index.html đã build."""
import html
import re
from pathlib import Path

from fastapi.responses import HTMLResponse

from .config import get_settings

_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"


def render(path: str, title: str, description: str, status: int = 200) -> HTMLResponse:
    base = get_settings().app_url.rstrip("/")
    esc = lambda t: html.escape(t, quote=True)  # noqa: E731 — mọi giá trị đưa vào HTML đều phải escape
    meta = "\n".join([
        '<meta property="og:site_name" content="MealMeal" />',
        '<meta property="og:type" content="website" />',
        f'<meta property="og:title" content="{esc(title)}" />',
        f'<meta property="og:description" content="{esc(description)}" />',
        f'<meta property="og:url" content="{esc(base + path)}" />',
        f'<meta property="og:image" content="{esc(base + "/img/og-share.png")}" />',
        '<meta property="og:image:width" content="1200" />',
        '<meta property="og:image:height" content="630" />',
        '<meta name="twitter:card" content="summary_large_image" />',
        f'<meta name="description" content="{esc(description)}" />',
    ])
    index = _DIST / "index.html"
    if index.is_file():
        doc = index.read_text(encoding="utf-8")
        doc = re.sub(r"<title>.*?</title>", lambda _: f"<title>{html.escape(title)}</title>", doc, count=1, flags=re.S)
        doc = doc.replace("</head>", meta + "\n</head>", 1)
    else:  # chưa build giao diện (chạy dev): vẫn trả thẻ xem trước
        doc = (f'<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>{html.escape(title)}</title>'
               f"{meta}</head><body>{html.escape(title)}</body></html>")
    return HTMLResponse(doc, status_code=status, headers={"Cache-Control": "no-cache"})
