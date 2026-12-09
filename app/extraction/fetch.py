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
# Tầng 2 chỉ cần tiếng: lấy luồng âm thanh nhỏ nếu nền tảng tách riêng (YouTube, Facebook).
AUDIO_FORMAT = "ba[abr<=64]/ba/b[height<=480]/b/bv*[height<=480]/bv*"
# TikTok: KHÔNG dùng luồng audio-only (`media.mp3`). Với video có giọng đọc thêm lúc dựng, luồng đó chỉ là nhạc nền
# và Whisper bịa ra "Hãy subscribe..." (đo ở docs/pipeline-eval-2026-12-03.md, F1). Bản gộp (3-20 MB) có đủ tiếng,
# và vì có sẵn hình nên tầng 3 dùng lại luôn, khỏi tải lần hai.
# Cao tối đa 1280 (= "720p" của TikTok, chiều cao báo theo cạnh dài): nhỏ hơn bản 1080p ~60% (tải nhanh hơn, giải mã
# ffmpeg nhanh hơn) mà vẫn đủ nét: tầng 3 thu về VIDEO_HEIGHT=720 và đọc lại địa chỉ ở 1024. Không có thì lấy tốt nhất.
MUXED_FORMAT = "b[height<=1280]/b/bv*+ba"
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


_curl_dns_lock = threading.Lock()
_curl_dns_checked = False


def configure_curl_dns(servers: str) -> bool:
    """Ép mọi kết nối của curl_cffi (yt-dlp dùng nó cho TikTok và các link cần giả trình duyệt) dùng DNS này thay vì
    danh sách DNS của hệ thống. Chỉ làm khi `servers` không rỗng và libcurl có c-ares. Trả True nếu đã áp dụng."""
    servers = ",".join(p.strip() for p in (servers or "").split(",") if p.strip())
    if not servers:
        return False
    try:
        from curl_cffi import curl as _curl
        from curl_cffi.const import CurlOpt
    except ImportError:
        return False
    cls = _curl.Curl
    base = getattr(cls.__init__, "_dns_base", cls.__init__)   # gọi lại không bọc chồng nhiều lớp

    def init(self, *a, **kw):
        base(self, *a, **kw)
        try:
            self.setopt(CurlOpt.DNS_SERVERS, servers)
        except Exception as e:  # noqa: BLE001 — libcurl không hỗ trợ: giữ DNS hệ thống
            log.warning("Không đặt được DNS cho curl_cffi (%s): %s", servers, e)

    init._dns_base = base
    cls.__init__ = init
    return True


def _apply_curl_dns() -> None:
    """Đọc CURL_DNS_SERVERS một lần (lười, để test và .env không bị đọc sớm khi import)."""
    global _curl_dns_checked
    if _curl_dns_checked:
        return
    with _curl_dns_lock:
        if _curl_dns_checked:
            return
        _curl_dns_checked = True
        servers = get_settings().curl_dns_servers
        if configure_curl_dns(servers):
            log.info("curl_cffi dùng DNS %s (CURL_DNS_SERVERS)", servers.strip())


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
    _apply_curl_dns()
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
    _apply_curl_dns()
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
    """Tải nguồn tiếng: luồng âm thanh nhỏ, riêng TikTok là bản gộp cả hình (xem MUXED_FORMAT)."""
    tiktok = _platform(url, (info or {}).get("extractor_key")) == "tiktok"
    return _download(url, workdir, "media", MUXED_FORMAT if tiktok else AUDIO_FORMAT, info, cancel)


def download_video(url: str, workdir: Path, info: dict | None = None,
                   cancel: threading.Event | None = None) -> Path:
    """Tải luồng hình cho tầng 3."""
    return _download(url, workdir, "source", VIDEO_FORMAT, info, cancel)


def download_picture(url: str, workdir: Path, info: dict | None = None,
                     cancel: threading.Event | None = None) -> Path:
    """Tải nguồn có hình để chụp khung (không cần tiếng): TikTok là bản gộp (luồng hình riêng không có), nơi khác là
    luồng hình nhỏ như tầng 3."""
    if _platform(url, (info or {}).get("extractor_key")) == "tiktok":
        return _download(url, workdir, "media", MUXED_FORMAT, info, cancel)
    return _download(url, workdir, "source", VIDEO_FORMAT, info, cancel)


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def to_jpeg(src: Path, dst: Path, height: int) -> Path:
    """Đổi một ảnh bất kỳ (webp / jpeg / heic...) thành JPEG cao tối đa `height`: gọn, đúng định dạng, và loại bỏ nội dung lạ."""
    _ffmpeg("-i", str(src), "-frames:v", "1", "-vf", f"scale=-2:min(ih\\,{height})", "-q:v", "3", str(dst))
    return dst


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


def extract_audio(media: Path, max_seconds: int | None = None, *, start: float | None = None,
                  length: float | None = None, name: str = "audio.mp3") -> Path | None:
    """start / length: chỉ lấy đoạn [start, start+length] giây (chia video dài thành đoạn); name: tên file đầu ra."""
    if not has_audio(media):
        return None
    out = media.with_name(name)
    # mp3 mono 16 kHz: nhỏ, đủ cho nhận dạng giọng nói. Tăng tốc (atempo) để Whisper tính ít giây hơn.
    speed = get_settings().asr_speed
    filters = ["-af", f"atempo={speed:.2f}"] if 0.5 <= speed <= 2.0 and speed != 1.0 else []
    cut = ["-t", str(max_seconds)] if max_seconds else []
    if length:
        cut = ["-ss", f"{max(start or 0, 0):.2f}", "-t", f"{length:.2f}"]
    _ffmpeg(*cut, "-i", str(media), "-vn", *filters, "-ac", "1", "-ar", "16000", "-b:a", "32k", str(out))
    return out


def cut_clip(video: Path, start: float, length: float, dst: Path) -> Path:
    """Cắt đoạn [start, start+length] ra file riêng (sao chép luồng, không mã hoá lại nên nhanh; điểm bắt đầu có thể lệch
    về khung khoá trước đó vài giây, các đoạn gối nhau nên không mất nội dung). Có thư mục riêng cho mỗi đoạn vì
    shrink_video ghi scene.mp4 / even.mp4 cạnh file nguồn."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    _ffmpeg("-ss", f"{max(start, 0):.2f}", "-i", str(video), "-t", f"{length:.2f}", "-c", "copy", "-an", str(dst))
    return dst


def extract_frames(video: Path, times: list[float], height: int, prefix: str = "vf") -> list[tuple[float, Path]]:
    """Mỗi mốc thời gian một ảnh JPEG, độ phân giải cao (đọc chữ nhỏ như địa chỉ). → [(mốc, ảnh)]; mốc lỗi thì bỏ qua."""
    out = []
    for i, t in enumerate(times):
        dst = video.with_name(f"{prefix}{i}.jpg")
        try:
            _ffmpeg("-ss", f"{max(t, 0):.2f}", "-i", str(video), "-frames:v", "1",
                    "-vf", f"scale=-2:min(ih\\,{height})", "-q:v", "3", str(dst))
        except subprocess.CalledProcessError:
            continue
        if dst.exists() and dst.stat().st_size:
            out.append((t, dst))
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


def probe_duration(video: Path) -> float | None:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                         capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return None


TAIL_GAP = 0.75   # trong những giây cuối video, cứ ~0.75 giây lấy một khung


def _select(gap: float, tail_from: float, scene: float | None = None) -> str:
    """Biểu thức `select` của ffmpeg: khung đầu + (đổi cảnh) + ít nhất một khung mỗi `gap` giây + khung dày ở đuôi."""
    parts = ["eq(n\\,0)"]
    if scene is not None:
        parts.append(f"gt(scene\\,{scene})")
    parts.append(f"gte(t-prev_selected_t\\,{gap:.3f})")
    parts.append(f"gte(t\\,{tail_from:.3f})*gte(t-prev_selected_t\\,{TAIL_GAP})")
    return "+".join(parts)


def shrink_video(video: Path, duration: float | None, *, max_frames: int | None = None,
                 frame_gap: float | None = None) -> Path:
    """Chọn các khung hình đáng xem, hạ độ phân giải, bỏ tiếng.

    Chỉ lấy khung lúc đổi cảnh là KHÔNG đủ: chữ nổi (tên quán, địa chỉ, giờ mở cửa) thường hiện giữa một cảnh hoặc ở
    mấy giây cuối, nơi không có đổi cảnh nào để bắt. Vì vậy mỗi bản đều có: khung đầu, ít nhất một khung mỗi vài giây,
    và các khung dày ở đuôi video. Bản `scene.mp4` thêm cả khung đổi cảnh (video review cắt cảnh liên tục nên vẫn gọn).
    Quá ít / quá nhiều khung thì dùng bản `even.mp4` (chỉ đều + đuôi). Hai bản được ghi trong MỘT lần giải mã.
    """
    s = get_settings()
    max_frames = max_frames or s.max_frames          # đoạn của video dài truyền trần riêng để tổng khung không phình ra
    gap = frame_gap or s.frame_gap_s
    scene, even = video.with_name("scene.mp4"), video.with_name("even.mp4")
    dur = duration or probe_duration(video) or 60
    target = min(max(int(dur / 2), s.min_frames), max_frames)
    tail_from = max(dur - s.tail_seconds, 0)
    scene_gap = max(gap, dur / max_frames)   # riêng khung theo thời gian không vượt max_frames
    scale = f"scale=-2:{s.video_height}"
    graph = (f"[0:v:0]split[a][b];"
             f"[a]select='{_select(scene_gap, tail_from, s.scene_threshold)}',{scale}[s];"
             f"[b]select='{_select(dur / target, tail_from)}',{scale}[e]")
    enc = ["-an", "-fps_mode", "vfr", "-c:v", "libx264", "-preset", "veryfast", "-crf", "32"]
    _ffmpeg("-i", str(video), "-filter_complex", graph,
            "-map", "[s]", *enc, "-frames:v", str(max_frames + 1), str(scene),
            "-map", "[e]", *enc, "-frames:v", str(max_frames + 8), str(even))
    if s.min_frames <= count_frames(scene) <= max_frames and scene.stat().st_size <= s.max_video_mb * 1024 * 1024:
        return scene
    return even
