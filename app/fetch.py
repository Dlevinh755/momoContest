"""Lấy metadata, tải video và chuẩn bị audio / video bằng yt-dlp + ffmpeg. Không dùng cookie."""
import subprocess
import time
from pathlib import Path

import yt_dlp

from .config import get_settings


class DownloadError(Exception):
    pass


def _platform(url: str, extractor: str | None) -> str:
    s = f"{url} {extractor or ''}".lower()
    for name in ("tiktok", "youtube", "facebook", "instagram"):
        if name in s or (name == "youtube" and "youtu.be" in s):
            return name
    return "other"


def _with_retry(fn, attempts: int = 3, delay: float = 2.0):
    """TikTok/Facebook hay trả lỗi tạm thời; thử lại vài lần trước khi bỏ cuộc."""
    for i in range(attempts):
        try:
            return fn()
        except yt_dlp.utils.DownloadError as e:
            if i == attempts - 1:
                raise DownloadError(str(e)) from e
            time.sleep(delay * (i + 1))


def fetch_metadata(url: str) -> dict:
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True}

    def go():
        with yt_dlp.YoutubeDL(opts) as ydl:
            return ydl.extract_info(url, download=False)

    info = _with_retry(go)
    return {
        "id": info.get("id"),
        "platform": _platform(url, info.get("extractor_key")),
        "title": info.get("title"),
        "description": info.get("description"),
        "tags": info.get("tags") or [],
        "location": info.get("location"),
        "uploader": info.get("uploader"),
        "duration": info.get("duration"),
        "upload_date": info.get("upload_date"),
        "thumbnail": info.get("thumbnail"),
    }


def download_video(url: str, workdir: Path) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    opts = {
        "quiet": True, "no_warnings": True, "noplaylist": True, "noprogress": True,
        "format": "bv*[height<=480]+ba/b[height<=480]/b",
        "merge_output_format": "mp4",
        "outtmpl": str(workdir / "source.%(ext)s"),
    }
    def go():
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])

    _with_retry(go)
    files = sorted(workdir.glob("source.*"))
    if not files:
        raise DownloadError("yt-dlp không tạo ra file")
    return files[0]


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def has_audio(video: Path) -> bool:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(video)],
        capture_output=True, text=True,
    )
    return bool(out.stdout.strip())


def extract_audio(video: Path) -> Path | None:
    if not has_audio(video):
        return None
    out = video.with_name("audio.mp3")
    # mp3 mono 16 kHz: nhỏ, đủ cho nhận dạng giọng nói
    _ffmpeg("-i", str(video), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k", str(out))
    return out


def shrink_video(video: Path, duration: float | None) -> Path:
    """Hạ về 480p, ~1 fps, bỏ khung trùng, bỏ tiếng. Video dài thì giảm fps."""
    s = get_settings()
    fps = 1.0
    if duration and duration > s.max_video_seconds:
        fps = max(0.1, s.max_video_seconds / duration)
    out = video.with_name("small.mp4")
    for _ in range(3):
        _ffmpeg("-i", str(video), "-an", "-vf", f"mpdecimate,fps={fps:.3f},scale=-2:480",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "32", str(out))
        if out.stat().st_size <= s.max_video_mb * 1024 * 1024:
            return out
        fps /= 2
    return out
