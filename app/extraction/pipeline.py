"""Pipeline 3 tầng, chạy từ rẻ đến đắt, dừng sớm khi kết quả đủ tốt.

Tầng 1: metadata → LLM text
Tầng 2: + transcript (Whisper) → LLM text
Tầng 3: + video đã thu nhỏ → LLM video
Mỗi tầng CỘNG THÊM nguồn vào ngữ cảnh, không thay thế nguồn trước.
"""
import json
import re
import shutil
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import logging

from pydantic import ValidationError

from ..core import openrouter, urls
from ..core.config import get_settings
from ..core.events import log_event
from ..places import library
from ..places import resolver as places
from ..places import shared
from . import fetch, jobs, place_images, prompts, segments, verify
from .schema import Extraction, LLMExtraction

log = logging.getLogger("uvicorn.error")

# Tăng khi pipeline thay đổi theo hướng cho kết quả tốt hơn: `app.cli reextract` chạy lại job có phiên bản thấp hơn.
# 1 = trước 2026-12-03; 2 = đòi địa chỉ, TikTok lấy tiếng từ bản gộp, gộp tầng 2 vào tầng 3, đọc lại địa chỉ.
PIPELINE_VERSION = 2


def parse_llm(text: str) -> LLMExtraction:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    start, end = t.find("{"), t.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("không tìm thấy JSON trong output")
    ex = LLMExtraction.model_validate(json.loads(t[start:end + 1]))
    for p in ex.places:
        p.dishes = clean_dishes(p.dishes)
        p.image = None      # ảnh quán do place_images chụp, không nhận từ model
    return ex


_SCORE_SUFFIX = re.compile(r"\s*[-–:(]\s*\d+(?:[.,]\d+)?\s*/\s*10\s*\)?\s*$")


def clean_dishes(dishes: list[str]) -> list[str]:
    """Bỏ điểm chấm (vd "Mì miso - 8.5/10") model hay ghi vào chỗ giá, và các mục trùng tên."""
    out: list[str] = []
    for d in dishes:
        d = _SCORE_SUFFIX.sub("", d or "").strip()
        if d and d.lower() not in (x.lower() for x in out):
            out.append(d)
    return out


def is_done(ex: LLMExtraction, min_conf: float, min_match: float, require_place: bool = True,
            require_address: bool = False) -> bool:
    """Đủ tốt để dừng. require_place=False khi đang tắt resolver: không cần place_id; khi đó require_address=True
    đòi mỗi quán phải có địa chỉ (không có địa chỉ thì chưa biết quán ở đâu, dù tên và confidence đã ổn)."""
    if not ex.places or ex.may_have_more_places:
        return False
    return all(
        p.name and p.confidence >= min_conf
        and ((p.place_id and (p.match or 0) >= min_match) if require_place
             else (not require_address or bool((p.address or "").strip())))
        for p in ex.places
    )


# Whisper bịa câu này (học từ phụ đề video YouTube) ở đoạn im lặng / chỉ có nhạc; tên kênh thay đổi
_HALLUCINATED = re.compile(
    r"h[ãa]y\s+(?:subscribe|đăng\s*ký)\s+cho\s+k[êe]nh\s+[^.!?\n]{0,60}?\s+để\s+không\s+bỏ\s+lỡ\s+những\s+video\s+hấp\s+dẫn\s*[.!]?",
    re.IGNORECASE)


def clean_transcript(text: str) -> str:
    """Bỏ câu Whisper bịa ở đoạn không có lời. Còn lại rỗng nghĩa là video không có lời nói."""
    return re.sub(r"\s{2,}", "  ", _HALLUCINATED.sub(" ", text or "")).strip()


@dataclass
class RunOutput:
    extraction: Extraction
    meta: dict = field(default_factory=dict)
    status: str = "done"
    error: str | None = None


def _extract(meta: dict, transcript: str | None, video: Path | None, *, model: str | None,
             job_id: str | None, tier: int, window: tuple[float, float] | None = None) -> tuple[LLMExtraction, float]:
    user = prompts.build_user_text(meta, transcript, video is not None, window)
    res = openrouter.chat(prompts.SYSTEM, user, video_path=video, model=model, job_id=job_id, tier=tier)
    cost = res.cost_usd
    try:
        return parse_llm(res.text), cost
    except (ValueError, ValidationError) as e:
        # Gọi lại 1 lần, chỉ gửi text (không gửi lại video) kèm lỗi để model sửa
        fix = f"{user}\n\n## OUTPUT TRƯỚC BỊ LỖI ({e})\n{res.text[:4000]}\nHãy trả lại đúng JSON theo schema."
        res2 = openrouter.chat(prompts.SYSTEM, fix, model=model, job_id=job_id, tier=tier)
        return parse_llm(res2.text), cost + res2.cost_usd


@contextmanager
def _timed(timings: dict, name: str):
    """Cộng dồn số giây của một bước vào `timings` (đo chỗ nào chậm; không đổi hành vi)."""
    t0 = time.monotonic()
    try:
        yield
    finally:
        timings[name] = round(timings.get(name, 0.0) + time.monotonic() - t0, 2)


def _prepare_audio(url: str, workdir: Path, info: dict | None, cancel: threading.Event,
                   max_seconds: int | None, timings: dict | None = None) -> tuple[Path, Path | None]:
    """Tải nguồn tiếng và chuyển thành mp3. Chạy song song với tầng 1 để không phải chờ."""
    timings = {} if timings is None else timings
    with _timed(timings, "download"):
        media = fetch.download_audio(url, workdir, info, cancel)
    with _timed(timings, "audio"):
        return media, fetch.extract_audio(media, max_seconds)


def _prepare_frames(media: Path, url: str, workdir: Path, info: dict | None, cancel: threading.Event,
                    duration: float | None, timings: dict) -> tuple[Path, Path]:
    """→ (video gốc, bản thu nhỏ gửi tầng 3). Dùng luôn file có hình, không thì tải luồng hình (YouTube)."""
    if fetch.has_video(media):
        video = media
    else:
        with _timed(timings, "download_video"):
            video = fetch.download_video(url, workdir, info, cancel)
    with _timed(timings, "shrink"):
        return video, fetch.shrink_video(video, duration)


def _run_window(i: int, window: tuple[float, float], media: Path, video: Path, meta: dict, workdir: Path,
                asr_model: str | None, llm_model: str | None, job_id: str | None) -> tuple[str, LLMExtraction, float]:
    """Một đoạn của video dài: cắt tiếng + hình, Whisper, thu nhỏ khung, một lời gọi LLM. → (transcript, kết quả, chi phí)."""
    start, end = window
    length = end - start
    cost = 0.0
    transcript = ""
    audio = fetch.extract_audio(media, start=start, length=length, name=f"audio{i}.mp3")
    if audio:
        asr = openrouter.transcribe(audio, model=asr_model, job_id=job_id)
        cost += asr.cost_usd
        transcript = clean_transcript(asr.text)
    clip = fetch.cut_clip(video, start, length, workdir / f"win{i}" / "clip.mp4")
    cfg = get_settings()
    small = fetch.shrink_video(clip, length, max_frames=cfg.chunk_max_frames, frame_gap=cfg.chunk_frame_gap_s)
    ex, c = _extract(meta, transcript, small, model=llm_model, job_id=job_id, tier=3, window=window)
    segments.shift_places(ex.places, start)
    return transcript, ex, cost + c


def run_tiers(url: str, *, job_id: str | None = None, force_all: bool = False,
              llm_model: str | None = None, asr_model: str | None = None, fresh: bool = False) -> RunOutput:
    """fresh=True: không tái dùng kết quả của job khác cùng video (dùng khi chạy lại một video đã có kết quả)."""
    s = get_settings()
    resolver = places.get_resolver(s.resolver)
    workdir = Path(s.tmp_dir) / (job_id or f"bench-{uuid.uuid4().hex[:8]}")
    total = 0.0
    timings: dict[str, float] = {}
    t_start = time.monotonic()
    cancel = threading.Event()
    background: list[Future] = []

    def spawn(fn, *args) -> Future:
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="prep")
        background.append(pool.submit(fn, *args))
        pool.shutdown(wait=False)
        return background[-1]

    def cleanup(_=None) -> None:
        if all(f.done() for f in background):
            shutil.rmtree(workdir, ignore_errors=True)

    out = RunOutput(extraction=Extraction())

    def finish(ex: LLMExtraction, tier: int, transcript: str | None) -> Extraction:
        resolved = [places.resolve(p, resolver) for p in ex.places] if resolver else list(ex.places)
        return Extraction(places=resolved, may_have_more_places=ex.may_have_more_places,
                          stopped_at_tier=tier, cost_usd=round(total, 6), transcript=transcript)

    def verify_step(video: Path) -> None:
        """Sau tầng 3: đặt needs_review, và (nếu bật) đọc lại địa chỉ lấy từ hình bằng ảnh độ phân giải cao.
        Lỗi ở bước đọc lại không được làm mất kết quả tầng 3 đã trả tiền."""
        nonlocal total
        ex = out.extraction
        ex.needs_review = not is_done(ex, s.min_confidence, s.min_match, resolver is not None, s.require_address)
        if not (s.verify_address and any(verify.needs_verify(p) for p in ex.places)):
            return
        try:
            with _timed(timings, "verify"):
                _, disagree, c = verify.verify(
                    video, ex.places, out.meta.get("duration") or fetch.probe_duration(video),
                    height=s.verify_height, max_frames=s.verify_max_frames, model=llm_model, job_id=job_id,
                    extract_frames=fetch.extract_frames)
            total += c
            ex.cost_usd = round(total, 6)
            ex.needs_review = not is_done(ex, s.min_confidence, s.min_match, resolver is not None, s.require_address)
            if disagree:
                ex.needs_review = True
        except Exception:  # noqa: BLE001
            log.exception("Đọc lại địa chỉ lỗi, giữ kết quả tầng 3")

    def images_step(video: Path) -> None:
        """Video nhiều quán: mỗi quán một khung hình riêng (place_images). Lỗi ở đây chỉ làm quán thiếu ảnh riêng."""
        ex = out.extraction
        if not (s.place_images and job_id and place_images.is_multi(ex.places)):
            return
        try:
            with _timed(timings, "place_images"):
                place_images.capture(video, job_id, ex.places, out.meta.get("duration") or fetch.probe_duration(video))
        except Exception:  # noqa: BLE001
            log.exception("Không chụp được ảnh riêng cho các quán của job %s", job_id)

    def good(ex: Extraction) -> bool:
        return not force_all and is_done(ex, s.min_confidence, s.min_match, resolver is not None, s.require_address)

    try:
        # Tầng 1
        jobs.set_stage(job_id, "metadata")
        try:
            with _timed(timings, "metadata"):
                out.meta = fetch.fetch_metadata(url)
        except fetch.DownloadError as e:
            out.status, out.error = "download_failed", str(e)[:500]
            return out

        info = out.meta.pop("_info", None)
        if out.meta.get("is_live"):
            out.status, out.error = "download_failed", "Video đang phát trực tiếp, hãy thử lại khi đã phát xong"
            return out
        # Video quá dài: chỉ nghe đoạn đầu và không chạy tầng 3 (tránh tốn tiền, đầy đĩa / RAM)
        too_long = 0 < s.max_video_seconds < (out.meta.get("duration") or 0)

        # Cùng video (khác link, vd link rút gọn) đã xử lý xong → dùng lại, không tốn thêm call model
        key = urls.video_key(out.meta)
        if key and job_id:
            jobs.set_video_key(job_id, key)
            prev = None if force_all or fresh else jobs.find_done_by_video_key(key, exclude_job=job_id)
            if prev and prev.result:
                out.extraction = prev.result.model_copy(update={"reused_from": prev.id, "cost_usd": 0.0})
                return out

        jobs.set_stage(job_id, "tier1")
        prep = spawn(_prepare_audio, url, workdir, info, cancel, s.max_video_seconds if too_long else None, timings)
        with _timed(timings, "llm1"):
            ex1, c = _extract(out.meta, None, None, model=llm_model, job_id=job_id, tier=1)
        total += c
        out.extraction = finish(ex1, 1, None)
        if good(out.extraction):
            return out
        if job_id and any(p.name for p in out.extraction.places):
            try:
                jobs.save_provisional(job_id, out.extraction)
            except Exception:  # noqa: BLE001
                log.exception("Không lưu được kết quả tạm của job %s", job_id)

        # Tầng 2 và 3: lỗi ở đây không được làm mất kết quả các tầng trước đã trả tiền.
        tier = 2
        try:
            jobs.set_stage(job_id, "download")
            try:
                media, audio = prep.result()
            except fetch.DownloadError as e:
                out.status, out.error = "download_failed", str(e)[:500]
                out.extraction.needs_review = True
                return out
            if s.merge_tier2 and not too_long:
                # Một lời gọi duy nhất có đủ ngữ cảnh; ASR và thu nhỏ video chạy chồng lên nhau
                windows = (segments.plan_windows(out.meta.get("duration"), s.chunk_min_s, s.chunk_s, s.chunk_overlap_s)
                           if s.chunk_long_videos else [])
                if windows:
                    # Video dài: mỗi đoạn có khung + lời nói + lời gọi riêng, chạy song song rồi gộp trùng
                    tier = 3
                    jobs.set_stage(job_id, "tier3")
                    if fetch.has_video(media):
                        video_src = media
                    else:
                        with _timed(timings, "download_video"):
                            video_src = fetch.download_video(url, workdir, info, cancel)
                    with _timed(timings, "chunks"), ThreadPoolExecutor(
                            max_workers=max(1, s.chunk_workers), thread_name_prefix="win") as pool:
                        futs = [pool.submit(_run_window, i, w, media, video_src, out.meta, workdir, asr_model,
                                            llm_model, job_id) for i, w in enumerate(windows)]
                        results = [f.result() for f in futs]
                    total += sum(r[2] for r in results)
                    transcript = chr(10).join(f"[{segments.shift_timestamp('00:00', w[0])}] {r[0]}"
                                           for w, r in zip(windows, results) if r[0])
                    merged = LLMExtraction(places=segments.merge_windows([r[1].places for r in results]),
                                           may_have_more_places=any(r[1].may_have_more_places for r in results))
                    out.extraction = finish(merged, 3, transcript)
                    verify_step(video_src)
                    images_step(video_src)
                    return out
                tier = 2   # nhãn lỗi: bước nghe (ASR) là "tầng 2", lời gọi có hình là "tầng 3"
                frames = spawn(_prepare_frames, media, url, workdir, info, cancel, out.meta.get("duration"), timings)
                transcript = ""
                if audio:
                    jobs.set_stage(job_id, "asr")
                    with _timed(timings, "asr"):
                        asr = openrouter.transcribe(audio, model=asr_model, job_id=job_id)
                    total += asr.cost_usd
                    transcript = clean_transcript(asr.text)
                tier = 3
                jobs.set_stage(job_id, "tier3")
                with _timed(timings, "wait_frames"):
                    source, small = frames.result()
                with _timed(timings, "llm3"):
                    ex3, c = _extract(out.meta, transcript, small, model=llm_model, job_id=job_id, tier=3)
                total += c
                out.extraction = finish(ex3, 3, transcript)
                verify_step(source)
                images_step(source)
                return out
            transcript = ""
            if audio:
                jobs.set_stage(job_id, "asr")
                with _timed(timings, "asr"):
                    asr = openrouter.transcribe(audio, model=asr_model, job_id=job_id)
                total += asr.cost_usd
                transcript = clean_transcript(asr.text)
            jobs.set_stage(job_id, "tier2")
            # Chưa có hình thì tải sẵn trong lúc tầng 2 phân tích; tầng 2 đủ tốt thì bỏ dở
            picture = None if too_long or fetch.has_video(media) else spawn(fetch.download_video, url, workdir, info, cancel)
            with _timed(timings, "llm2"):
                ex2, c = _extract(out.meta, transcript, None, model=llm_model, job_id=job_id, tier=2)
            total += c
            out.extraction = finish(ex2, 2, transcript)
            if too_long:
                out.extraction.needs_review = True
                return out
            if good(out.extraction):
                return out
            # Tầng 3 là bước đắt nhất: đã có tên quán đủ tin cậy VÀ địa chỉ thì dừng, đánh dấu cần xem lại.
            # Thiếu địa chỉ thì vẫn lên tầng 3: địa chỉ thường chỉ hiện trên hình ở cuối video.
            if not force_all and is_done(out.extraction, s.tier2_accept_confidence, s.min_match, False,
                                         s.require_address):
                out.extraction.needs_review = True
                return out

            # Tầng 3
            tier = 3
            jobs.set_stage(job_id, "tier3")
            with _timed(timings, "wait_video"):   # chờ tải hình (chỉ khi nguồn tiếng không có hình, vd YouTube)
                video = media if picture is None else picture.result()
            with _timed(timings, "shrink"):
                small = fetch.shrink_video(video, out.meta.get("duration"))
            with _timed(timings, "llm3"):
                ex3, c = _extract(out.meta, transcript, small, model=llm_model, job_id=job_id, tier=3)
            total += c
            out.extraction = finish(ex3, 3, transcript)
            verify_step(video)
            images_step(video)
            return out
        except Exception as e:  # noqa: BLE001 — giữ kết quả tốt nhất đã có
            out.status = "partial"
            out.error = f"Tầng {tier} lỗi: {type(e).__name__}: {e}"[:1000]
            out.extraction.needs_review = True
            out.extraction.cost_usd = round(total, 6)
            return out
    finally:
        out.extraction.timings = {**timings, "total": round(time.monotonic() - t_start, 2)}
        # Bỏ dở việc tải còn chạy; dọn thư mục khi luồng tải dừng hẳn, không bắt người dùng chờ.
        cancel.set()
        cleanup()
        for f in background:
            f.add_done_callback(cleanup)


# ---------- hàng đợi ----------
# Chạy riêng (không dùng threadpool của FastAPI) để video chờ không chiếm chỗ của các request khác,
# và giới hạn số video xử lý cùng lúc vì ffmpeg tốn CPU/RAM.
_queue: ThreadPoolExecutor | None = None
_queue_lock = threading.Lock()


def submit(job_id: str, url: str) -> None:
    global _queue
    with _queue_lock:
        if _queue is None:
            _queue = ThreadPoolExecutor(max_workers=max(1, get_settings().max_concurrent_jobs),
                                        thread_name_prefix="job")
        _queue.submit(run, job_id, url)


def shutdown_queue() -> None:
    global _queue
    with _queue_lock:
        if _queue is not None:
            _queue.shutdown(wait=False, cancel_futures=True)
            _queue = None


# Nơi khác (vd chat) muốn biết khi một job chạy xong mà extraction không phụ thuộc ngược vào họ
_finish_listeners: list = []


def add_finish_listener(fn) -> None:
    """Đăng ký hàm fn(job_id) gọi sau khi job kết thúc (xong hoặc lỗi), đã đồng bộ quán. Lỗi trong fn không ảnh hưởng job."""
    if fn not in _finish_listeners:
        _finish_listeners.append(fn)


def _notify_finished(job_id: str) -> None:
    for fn in list(_finish_listeners):
        try:
            fn(job_id)
        except Exception:  # noqa: BLE001
            log.exception("Listener sau job %s bị lỗi", job_id)


def _backfill_images(url: str, job_id: str, ex: Extraction) -> None:
    """Video nhiều quán mà pipeline dừng sớm (vd caption đã đủ địa chỉ nên không tải hình) thì chưa có ảnh riêng cho từng
    quán: tải video và chụp bù (không tốn tiền model, chỉ thêm vài giây). Chạy TRƯỚC khi báo job xong để thẻ gửi vào chat
    đã mang ảnh riêng. Lỗi chỉ làm quán thiếu ảnh riêng; admin có nút chụp lại."""
    if not (get_settings().place_images and place_images.is_multi(ex.places)):
        return
    if all(p.image for p in ex.places if p.name):
        return
    try:
        place_images.capture_from_url(url, job_id, ex.places)
    except Exception:  # noqa: BLE001
        log.exception("Không chụp bù được ảnh riêng cho các quán của job %s", job_id)


def run(job_id: str, url: str) -> None:
    jobs.update_job(job_id, "running")
    t0 = time.monotonic()
    try:
        out = run_tiers(url, job_id=job_id)
    except Exception as e:  # noqa: BLE001 — job nền phải luôn ghi lại lỗi
        jobs.update_job(job_id, "error", error=f"{type(e).__name__}: {e}"[:1000])
        _log_finished(job_id, url, "error", None, round(time.monotonic() - t0, 1))
        _notify_finished(job_id)
        return
    ex = out.extraction
    ex.duration_s = round(time.monotonic() - t0, 1)
    if out.meta:
        ex.title, ex.platform, ex.thumbnail = out.meta.get("title"), out.meta.get("platform"), out.meta.get("thumbnail")
        # URL ảnh bìa của CDN có hạn (hết hạn thì 403): lưu bản của mình, lỗi thì giữ URL gốc
        ex.thumbnail = place_images.store_cover(job_id, ex.thumbnail) or ex.thumbnail
        if not ex.reused_from:
            jobs.save_video(url, job_id, out.meta, ex)
    if out.status == "done" and not ex.reused_from:
        _backfill_images(url, job_id, ex)
    jobs.update_job(job_id, out.status, result=ex, error=out.error, version=PIPELINE_VERSION)
    try:  # quán mới xuất hiện trong thư viện của những người đã lưu video này; lỗi ở đây không được làm hỏng job
        shared.sync_job(job_id)
    except Exception:  # noqa: BLE001
        log.exception("Không đồng bộ được quán đã lưu của job %s", job_id)
    _log_finished(job_id, url, out.status, ex, ex.duration_s)
    _notify_finished(job_id)


def _log_finished(job_id: str, url: str, status: str, ex: Extraction | None, duration_s: float | None) -> None:
    """Event `extraction_finished` cho mọi người đang giữ video này (đo phễu: gửi link → trích xuất xong).
    Chỉ ghi khi job thật sự chạy; video có sẵn kết quả đã có `video_submitted` với cached=true."""
    data = {"status": status, "platform": (ex.platform if ex else None) or urls.platform_of(url),
            "latency_s": duration_s}
    if ex:
        data.update(timings=ex.timings, stopped_at_tier=ex.stopped_at_tier, needs_review=ex.needs_review, places=len(ex.places),
                    reused=bool(ex.reused_from))
    try:
        for uid in library.job_owner_ids(job_id):
            log_event(uid, "extraction_finished", job_id, data)
    except Exception:  # noqa: BLE001 — đo lường không được làm hỏng job
        log.exception("Không ghi được event extraction_finished của job %s", job_id)
