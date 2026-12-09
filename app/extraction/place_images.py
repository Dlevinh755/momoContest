"""Ảnh riêng cho từng quán của video NHIỀU quán.

Trước đây mọi quán của một video dùng chung ảnh bìa của video, nên thẻ trong danh sách giống hệt nhau. Ở đây mỗi quán
được một khung hình lấy từ chính video, chỉ để phân biệt các quán với nhau (không cần đẹp, không cần đúng 100% cảnh quán).

Chọn mốc: model trả `timestamps` = lúc quán hiện lên (tên quán chạy chữ, người nói nhắc tới). Lấy đúng mốc đó hay trúng
cảnh chuyển / lớp chữ che hình, nên LÙI vài giây (`place_image_back_s`) — nhưng không lùi qua mốc của quán đứng trước, vì
như vậy sẽ chụp trúng cảnh của quán trước. Quán không có mốc thì rải đều theo độ dài video. Mốc hai quán trùng nhau vẫn
được tách ra, nên các quán của cùng một video không bao giờ chung một khung.

ẢNH BÌA của video cũng lưu ở đây (`store_cover`): `thumbnail` yt-dlp trả là URL ký có hạn của CDN (TikTok `x-expires`),
quá hạn thì 403 và giao diện rơi về ảnh mặc định, nên tải về lúc trích xuất và dùng bản lưu (`cover-<token>.jpg`).

File: `<thư mục chứa DB>/place_images/<job_id>/<token>.jpg`, phục vụ ở `GET /place-img/<job_id>/<token>.jpg`; đường dẫn
nằm trong `Place.image` của kết quả job (không cần bảng mới, và chạy lại / gộp quán theo chỉ số không làm lệch ảnh).
Mọi lỗi ở đây chỉ làm quán thiếu ảnh riêng, không được làm hỏng job.
"""
import ipaddress
import logging
import math
import re
import shutil
import socket
import uuid
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..core.config import get_settings
from . import fetch
from .schema import Place
from .verify import parse_ts

log = logging.getLogger("uvicorn.error")

router = APIRouter()

MIN_STEP = 0.5            # hai ảnh của cùng một video cách nhau ít nhất ngần này giây
MIN_PLACES = 2            # chỉ video có từ ngần này quán (có tên) mới chụp: một quán dùng ảnh bìa là đủ
_JOB = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_FILE = re.compile(r"^(?:cover-)?[a-f0-9]{6,32}\.jpg$")
URL_PREFIX = "/place-img"
COVER = "cover-"           # tên file ảnh bìa; prune KHÔNG xoá (chỉ store_cover thay thế khi lưu bản mới)
COVER_MAX_BYTES = 8 * 1024 * 1024
COVER_HOPS = 3             # số lần chuyển hướng tối đa khi tải ảnh bìa


def images_root() -> Path:
    return Path(get_settings().db_path).resolve().parent / "place_images"


def _job_dir(job_id: str) -> Path | None:
    return images_root() / job_id if _JOB.match(job_id or "") else None


def named(places: list[Place]) -> list[int]:
    return [i for i, p in enumerate(places) if p.name]


def is_multi(places: list[Place]) -> bool:
    return len(named(places)) >= MIN_PLACES


def _first_ts(p: Place) -> float | None:
    got = [t for t in (parse_ts(x) for x in p.timestamps[:3]) if t is not None]
    return min(got) if got else None


def _snap(t: float) -> float:
    return round(t * 2) / 2


def _even(n: int, duration: float | None) -> list[float]:
    """n mốc rải đều, mỗi mốc ở GIỮA phần video của quán đó (không biết độ dài thì cách nhau 3 giây)."""
    if duration and duration > 0:
        return [_snap(duration * (k + 0.5) / n) for k in range(n)]
    return [k * 3.0 for k in range(n)]


def pick_times(places: list[Place], duration: float | None, back_s: float) -> dict[int, float]:
    """{chỉ số quán: giây cần lấy khung} cho các quán có tên. Các giá trị luôn khác nhau từng đôi một (cách >= MIN_STEP)."""
    idxs = named(places)
    n = len(idxs)
    if not n:
        return {}
    last = math.floor(max((duration or 0) - 0.2, 0) * 2) / 2 if duration else None
    even = _even(n, duration)
    raw = {}
    for k, i in enumerate(idxs):
        t = _first_ts(places[i])
        raw[i] = t if t is not None else even[k]
    if last is not None:
        raw = {i: min(t, last) for i, t in raw.items()}

    out: dict[int, float] = {}
    prev_raw: float | None = None
    prev_t: float | None = None
    for i in sorted(idxs, key=lambda i: (raw[i], i)):
        r = raw[i]
        lower = 0.0 if prev_raw is None else prev_raw + MIN_STEP
        t = max(r - back_s, lower, 0.0)
        if t > r:                    # mốc quán này sát mốc quán trước: không còn chỗ để lùi, lấy đúng mốc
            t = r
        if prev_t is not None and t < prev_t + MIN_STEP:
            t = prev_t + MIN_STEP
        out[i] = _snap(t)
        prev_raw, prev_t = r, out[i]

    ts = sorted(out.values())
    clash = any(b - a < MIN_STEP - 1e-9 for a, b in zip(ts, ts[1:]))
    if clash or (last is not None and ts[-1] > last):
        # mốc dồn cục (hoặc vượt hết video): bỏ mốc của model, chia đều để chắc chắn mỗi quán một khung khác nhau
        return {i: even[k] for k, i in enumerate(idxs)}
    return out


def capture(video: Path, job_id: str, places: list[Place], duration: float | None) -> int:
    """Chụp khung cho từng quán có tên, ghi file vào thư mục ảnh và gán `Place.image` (sửa trực tiếp `places`).
    Trả số quán có ảnh mới. Quán không chụp được giữ nguyên `image` cũ (nếu có)."""
    s = get_settings()
    target = _job_dir(job_id)
    if not target:
        return 0
    times = pick_times(places, duration, s.place_image_back_s)
    if not times:
        return 0
    got = dict(fetch.extract_frames(video, sorted(set(times.values())), s.place_image_height, prefix="pi"))
    target.mkdir(parents=True, exist_ok=True)
    done = 0
    for i, t in times.items():
        src = got.get(t)
        if not src:
            continue
        name = f"{uuid.uuid4().hex[:10]}.jpg"
        shutil.move(str(src), str(target / name))
        places[i].image = f"{URL_PREFIX}/{job_id}/{name}"
        done += 1
    return done


def capture_from_url(url: str, job_id: str, places: list[Place], meta: dict | None = None) -> int:
    """Tải lại video rồi chụp khung cho từng quán (`capture`). Dùng khi pipeline đã dừng sớm (caption đủ địa chỉ nên không
    tải hình) và khi admin chụp lại cho video cũ. Không gọi model. Lỗi tải / không có hình thì ném ngoại lệ."""
    workdir = Path(get_settings().tmp_dir) / f"img-{job_id}"
    try:
        meta = dict(meta) if meta is not None else fetch.fetch_metadata(url)   # đã có metadata thì khỏi gọi yt-dlp lần nữa
        info = meta.pop("_info", None)
        video = fetch.download_picture(url, workdir, info)
        if not fetch.has_video(video):
            raise ValueError("nguồn tải về không có hình")
        return capture(video, job_id, places, meta.get("duration") or fetch.probe_duration(video))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def is_local(url: str | None) -> bool:
    """Ảnh đã lưu trên server này (khác URL của CDN bên ngoài)."""
    return bool(url) and url.startswith(URL_PREFIX + "/")


def _public_https(url: str) -> bool:
    """Chỉ https tới địa chỉ IP công khai: URL ảnh do nền tảng bên ngoài trả, không để server bị dùng làm trung gian
    gọi vào mạng nội bộ / localhost / metadata của cloud."""
    u = urlparse(url)
    if u.scheme != "https" or not u.hostname:
        return False
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP)
        return bool(infos) and all(ipaddress.ip_address(i[4][0]).is_global for i in infos)
    except (OSError, ValueError):
        return False


def _fetch_image(url: str, dst: Path) -> bool:
    """Tải ảnh về `dst` (<= COVER_MAX_BYTES, phải là image/*). Tự theo chuyển hướng nhưng kiểm tra lại từng chặng."""
    cur = url
    for _ in range(COVER_HOPS + 1):
        if not _public_https(cur):
            return False
        with httpx.stream("GET", cur, follow_redirects=False, timeout=httpx.Timeout(15.0, connect=5.0),
                          headers={"User-Agent": "Mozilla/5.0"}) as r:
            if r.is_redirect:
                loc = r.headers.get("location")
                if not loc:
                    return False
                cur = urljoin(cur, loc)
                continue
            if r.status_code != 200 or not r.headers.get("content-type", "").lower().startswith("image/"):
                return False
            size = 0
            with dst.open("wb") as f:
                for chunk in r.iter_bytes():
                    size += len(chunk)
                    if size > COVER_MAX_BYTES:
                        return False
                    f.write(chunk)
            return size > 0
    return False


def store_cover(job_id: str, thumb_url: str | None) -> str | None:
    """Tải ảnh bìa của video về lưu cạnh DB, trả đường dẫn `/place-img/...` (hoặc None nếu tắt / không tải được: nơi gọi
    giữ URL gốc). URL đã là bản lưu thì trả nguyên. Bản bìa cũ của job bị thay. Không bao giờ ném ngoại lệ."""
    s = get_settings()
    if is_local(thumb_url):
        return thumb_url
    target = _job_dir(job_id)
    if not (s.cover_images and thumb_url and target):
        return None
    work = Path(s.tmp_dir) / f"cover-{job_id}-{uuid.uuid4().hex[:6]}"
    try:
        work.mkdir(parents=True, exist_ok=True)
        raw = work / "raw"
        if not _fetch_image(thumb_url, raw):
            return None
        out = fetch.to_jpeg(raw, work / "cover.jpg", s.place_image_height)
        if not out.exists() or not out.stat().st_size:
            return None
        target.mkdir(parents=True, exist_ok=True)
        old = list(target.glob(COVER + "*.jpg"))
        name = f"{COVER}{uuid.uuid4().hex[:10]}.jpg"
        shutil.move(str(out), str(target / name))
        for f in old:
            f.unlink(missing_ok=True)
        return f"{URL_PREFIX}/{job_id}/{name}"
    except Exception:  # noqa: BLE001 — mất ảnh bìa không được làm hỏng job
        log.exception("Không lưu được ảnh bìa của job %s", job_id)
        return None
    finally:
        shutil.rmtree(work, ignore_errors=True)


def prune(job_id: str, keep: set[str | None]) -> None:
    """Xoá file ảnh của job mà không quán nào còn trỏ tới (sau khi chụp lại / chạy lại video)."""
    target = _job_dir(job_id)
    if not target or not target.is_dir():
        return
    wanted = {u.rsplit("/", 1)[-1] for u in keep if u}
    for f in target.iterdir():
        if f.name not in wanted and not f.name.startswith(COVER):
            f.unlink(missing_ok=True)
    if not any(target.iterdir()):
        target.rmdir()


def remove_jobs(job_ids: list[str]) -> None:
    """Xoá hẳn thư mục ảnh của các job (khi job bị xoá)."""
    for jid in job_ids:
        target = _job_dir(jid)
        if target:
            shutil.rmtree(target, ignore_errors=True)


@router.get("/place-img/{job_id}/{name}", include_in_schema=False)
def get_image(job_id: str, name: str) -> FileResponse:
    """Công khai như ảnh bìa video: đường dẫn có job_id + token ngẫu nhiên, và thẻ quán chia sẻ cần xem được ảnh."""
    target = _job_dir(job_id)
    if not target or not _FILE.match(name):
        raise HTTPException(404)
    path = target / name
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type="image/jpeg",
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})
