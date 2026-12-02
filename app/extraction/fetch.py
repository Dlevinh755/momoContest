"""Lấy metadata, tải video và chuẩn bị audio / video bằng yt-dlp + ffmpeg. Không dùng cookie."""
import logging
import subprocess
import threading
import time
from pathlib import Path

import yt_dlp

from ..core.config import get_settings


log = logging.getLogger("uvicorn.error")

MAX_FILESIZE = 300 * 1024 * 1024  # chặn file quá lớn làm đầy đĩa / RAM của server nhỏ
# Tầng 2 chỉ cần tiếng: lấy luồng âm thanh nhỏ nếu nền tảng tách riêng (YouTube, Facebook). TikTok gộp sẵn
# hình + tiếng nên rơi xuống bản gộp, và tầng 3 dùng lại file đó chứ không tải lần hai.
AUDIO_FORMAT = "ba[abr<=64]/ba/b[height<=480]/b/bv*[height<=480]/bv*"
# Tầng 3 chỉ cần hình và sẽ thu về 360p: tải luồng hình không tiếng, khỏi phải ghép
VIDEO_FORMAT = "bv*[height<=360]/bv*[height<=480]/b[height<=480]/b"

Cancelled = yt_dlp.utils.DownloadCancelled


class DownloadError(Exception):
    pass


def _platform(url: str, extractor: str | None) -> str:
    s = f"{url} {extractor or ''}".lower()
    for name in ("tiktok", "youtube", "facebook", "instagram"):
        if name in s or (name == "youtube" and "youtu.be" in s):
            return name
    return "other"


def _with_retry(fn, attempts: int = 3, delay: float = 2.0, cancel: threading.Event | None = None):
    """TikTok/Facebook hay trả lỗi tạm thời; thử lại vài lần trước khi bỏ cuộc."""
    for i in range(attempts):
        if cancel and cancel.is_set():
            raise Cancelled
        try:
            return fn()
        except yt_dlp.utils.DownloadError as e:
            if i == attempts - 1:
                raise DownloadError(str(e)) from e
            if cancel:
                cancel.wait(delay * (i + 1))
            else:
                time.sleep(delay * (i + 1))


def fetch_metadata(url: str) -> dict:
    """Metadata của video. Khoá `_info` là kết quả thô của yt-dlp, để bước tải khỏi phải hỏi nền tảng lần hai."""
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
        "is_live": bool(info.get("is_live")),
        "_info": info,
    }


def _files(workdir: Path, name: str) -> list[Path]:
    return sorted(f for f in workdir.glob(f"{name}.*") if f.suffix not in (".part", ".ytdl"))


def _download(url: str, workdir: Path, name: str, fmt: str, info: dict | None,
              cancel: threading.Event | None) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)

    def hook(_):
        if cancel and cancel.is_set():
            raise Cancelled

    opts = {
        "quiet": True, "no_warnings": True, "noplaylist": True, "noprogress": True,
        "format": fmt, "merge_output_format": "mp4", "max_filesize": MAX_FILESIZE,
        "outtmpl": str(workdir / f"{name}.%(ext)s"), "progress_hooks": [hook],
    }
    if info:
        # Dùng lại metadata đã lấy (như --load-info-json). Nếu nền tảng không chịu thì hỏi lại từ đầu ở dưới.
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.process_ie_result(ydl.sanitize_info(info, remove_private_keys=True), download=True)
            if files := _files(workdir, name):
                return files[0]
        except Cancelled:
            raise
        except Exception as e:  # noqa: BLE001
            log.info("Tải bằng metadata có sẵn lỗi, lấy lại từ đầu: %s", str(e)[:200])
        for f in workdir.glob(f"{name}.*"):
            f.unlink(missing_ok=True)

    def go():
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])

    _with_retry(go, cancel=cancel)
    files = _files(workdir, name)
    if not files:
        raise DownloadError("yt-dlp không tạo ra file (có thể video quá lớn)")
    return files[0]


def download_audio(url: str, workdir: Path, info: dict | None = None,
                   cancel: threading.Event | None = None) -> Path:
    """Tải nguồn tiếng (có thể là file gộp cả hình nếu nền tảng không tách)."""
    return _download(url, workdir, "media", AUDIO_FORMAT, info, cancel)


def download_video(url: str, workdir: Path, info: dict | None = None,
                   cancel: threading.Event | None = None) -> Path:
    """Tải luồng hình cho tầng 3."""
    return _download(url, workdir, "source", VIDEO_FORMAT, info, cancel)


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def _has_stream(media: Path, kind: str) -> bool:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", kind, "-show_entries", "stream=index", "-of", "csv=p=0", str(media)],
        capture_output=True, text=True,
    )
    return bool(out.stdout.strip())


def has_audio(media: Path) -> bool:
    return _has_stream(media, "a")


def has_video(media: Path) -> bool:
    return _has_stream(media, "V")  # V: bỏ qua ảnh bìa nhúng trong file âm thanh


def extract_audio(media: Path, max_seconds: int | None = None) -> Path | None:
    if not has_audio(media):
        return None
    out = media.with_name("audio.mp3")
    # mp3 mono 16 kHz: nhỏ, đủ cho nhận dạng giọng nói. Tăng tốc (atempo) để Whisper tính ít giây hơn.
    speed = get_settings().asr_speed
    filters = ["-af", f"atempo={speed:.2f}"] if 0.5 <= speed <= 2.0 and speed != 1.0 else []
    cut = ["-t", str(max_seconds)] if max_seconds else []
    _ffmpeg(*cut, "-i", str(media), "-vn", *filters, "-ac", "1", "-ar", "16000", "-b:a", "32k", str(out))
    return out


def count_frames(video: Path) -> int:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
         "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(video)],
        capture_output=True, text=True,
    )
    try:
        return int(out.stdout.strip().split(",")[0])
    except ValueError:
        return 0


def shrink_video(video: Path, duration: float | None) -> Path:
    """Chỉ giữ khung hình khi cảnh thay đổi (+ khung đầu), hạ độ phân giải, bỏ tiếng.

    Video review thường cắt cảnh liên tục nên lấy theo cảnh ít khung hơn nhiều so với 1 khung/giây.
    Ít khung quá (video quay liền một cảnh) hoặc nhiều quá thì dùng bản lấy mẫu đều theo thời gian.
    Hai bản được ghi trong MỘT lần giải mã (giải mã là phần tốn thời gian nhất).
    """
    s = get_settings()
    scene, even = video.with_name("scene.mp4"), video.with_name("even.mp4")
    dur = duration or 60
    target = min(max(int(dur / 2), s.min_frames), s.max_frames)
    graph = (f"[0:v:0]split[a][b];"
             f"[a]select='eq(n\\,0)+gt(scene\\,{s.scene_threshold})',scale=-2:{s.video_height}[s];"
             f"[b]fps={target / dur:.4f},scale=-2:{s.video_height}[e]")
    enc = ["-an", "-fps_mode", "vfr", "-c:v", "libx264", "-preset", "veryfast", "-crf", "32"]
    _ffmpeg("-i", str(video), "-filter_complex", graph,
            "-map", "[s]", *enc, "-frames:v", str(s.max_frames + 1), str(scene),
            "-map", "[e]", *enc, str(even))
    if s.min_frames <= count_frames(scene) <= s.max_frames and scene.stat().st_size <= s.max_video_mb * 1024 * 1024:
        return scene
    return even
