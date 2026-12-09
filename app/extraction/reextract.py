"""Chạy lại pipeline cho video đã có kết quả (kết quả được cache nên cải tiến pipeline không tự áp dụng cho video cũ).

Dữ liệu người dùng (sao, bình luận, danh sách, sửa tay) gắn với quán qua `(job_id, chỉ số quán)` (xem places/shared.py),
nên chạy lại KHÔNG ĐƯỢC đổi thứ tự hay xoá quán: nếu không, sao của quán này sẽ đổ sang quán khác. Quy tắc gộp
(`merge_places`):
  - quán mới khớp một quán cũ (tên giống, chưa bị quán mới khác chiếm) → ghi vào ĐÚNG chỉ số cũ;
  - quán mới không khớp quán nào → nối vào CUỐI danh sách;
  - quán cũ không còn xuất hiện → giữ nguyên, không xoá.
Trường nào quán mới đọc được thì thay, trừ tên / địa chỉ: chỉ thay khi lần đọc mới tự tin ít nhất bằng lần cũ
(lần chạy lại có thể kém hơn lần cũ vì model đọc chữ dao động).
"""
import logging
from dataclasses import dataclass

from rapidfuzz import fuzz

from ..core.config import get_settings
from ..places import shared
from ..places.resolver import norm
from . import fetch, jobs, pipeline, place_images
from .schema import Extraction, LLMExtraction, Place

log = logging.getLogger("uvicorn.error")

NAME_MATCH = 85          # fuzz.token_set_ratio tối thiểu để coi hai tên là một quán
EST_COST_USD = 0.002     # ước tính mỗi video chạy lại (để xem trước và đặt trần chi phí)

# nhóm trường được thay cùng nhau khi lần đọc mới tự tin ít nhất bằng lần cũ
_IDENTITY = ("name", "address", "district", "city", "confidence", "evidence", "timestamps")
# trường mô tả: có giá trị mới thì lấy (prompt mới cho món + giá cụ thể, bỏ từ chung chung)
_DESCRIPTIVE = ("dishes", "price_range", "price_min", "price_max", "opening_hours", "review", "category", "vibe_tags")
# trường do resolver điền (theo tên + địa chỉ mới)
_RESOLVED = ("place_id", "resolved_name", "resolved_address", "lat", "lon", "maps_url", "match", "candidates")


def _score(old: Place, new: Place) -> int:
    """Độ giống của quán cũ và quán mới (0 = không khớp). Cộng điểm khi số nhà trùng để phân biệt chi nhánh."""
    if not old.name or not new.name:
        return 0
    r = fuzz.token_set_ratio(norm(old.name), norm(new.name))
    if r < NAME_MATCH:
        return 0
    bonus = 0
    if old.address and new.address and shared.house_number(old.address) == shared.house_number(new.address):
        bonus = 20
    return r + bonus


def _improve(old: Place, new: Place) -> Place:
    out = old.model_copy(deep=True)
    if new.confidence >= old.confidence:
        for f in _IDENTITY:
            v = getattr(new, f)
            if v not in (None, "", [], 0.0) or f == "confidence":
                setattr(out, f, v)
    for f in _DESCRIPTIVE:
        v = getattr(new, f)
        if v not in (None, "", []):
            setattr(out, f, v)
    for f in _RESOLVED:
        v = getattr(new, f)
        if v not in (None, "", []):
            setattr(out, f, v)
    if not out.image and new.image:      # quán cũ chưa có ảnh riêng: nhận ảnh của lần chạy này
        out.image = new.image
    return out


def merge_places(old: list[Place], new: list[Place]) -> list[Place]:
    result = [p.model_copy(deep=True) for p in old]
    used: set[int] = set()
    extras: list[Place] = []
    for n in new:
        best, best_score = None, 0
        for i, o in enumerate(old):
            if i in used:
                continue
            sc = _score(o, n)
            if sc > best_score:
                best, best_score = i, sc
        if best is None:
            if n.name:
                extras.append(n.model_copy(deep=True))
            continue
        used.add(best)
        result[best] = _improve(result[best], n)
    return result + extras


@dataclass
class Outcome:
    job_id: str
    ok: bool
    before: list[Place]
    after: list[Place]
    cost: float = 0.0
    note: str = ""


def reextract_job(job_id: str) -> Outcome:
    """Chạy lại một job `done`, gộp kết quả theo `merge_places`, đồng bộ quán đã lưu. Lỗi / kết quả rỗng thì giữ nguyên."""
    job = jobs.get_job(job_id)
    if not job or job.status != "done" or not job.result:
        return Outcome(job_id, False, [], [], note="job không ở trạng thái done")
    before = job.result.places
    try:
        out = pipeline.run_tiers(job.url, job_id=job_id, fresh=True)
    except Exception as e:  # noqa: BLE001
        log.exception("Chạy lại job %s lỗi", job_id)
        return Outcome(job_id, False, before, before, note=f"{type(e).__name__}: {e}"[:200])
    cost = out.extraction.cost_usd
    if out.status != "done" or not out.extraction.places:
        place_images.prune(job_id, {p.image for p in before})     # ảnh vừa chụp mà kết quả không dùng
        return Outcome(job_id, False, before, before, cost, note=out.error or f"trạng thái {out.status}, không có quán")

    s = get_settings()
    merged = merge_places(before, out.extraction.places)
    ex: Extraction = out.extraction.model_copy(update={
        "places": merged,
        "needs_review": not pipeline.is_done(LLMExtraction(places=merged), s.min_confidence, s.min_match, False,
                                             s.require_address) or out.extraction.needs_review,
        "title": job.result.title or out.extraction.title,
        "thumbnail": job.result.thumbnail or out.extraction.thumbnail,
        "platform": job.result.platform or out.extraction.platform,
    })
    jobs.update_job(job_id, "done", result=ex, version=pipeline.PIPELINE_VERSION)
    place_images.prune(job_id, {p.image for p in merged})
    if out.meta:
        jobs.save_video(job.url, job_id, out.meta, ex)
    shared.sync_job(job_id)          # idempotent: quán mới nối cuối được đưa vào thư viện người đang giữ video
    shared.refresh_from_job(job_id)  # quán dùng chung trước đây chưa có địa chỉ thì điền địa chỉ mới
    return Outcome(job_id, True, before, merged, cost)


def recapture_images(job_id: str) -> Outcome:
    """Chụp lại ảnh riêng cho các quán của một video nhiều quán đã xong (video cũ dùng chung một ảnh bìa). KHÔNG gọi model
    (chi phí 0): chỉ tải lại video, lấy khung theo `timestamps` đã lưu (lùi vài giây, xem place_images) rồi ghi `Place.image`.
    Chỉ số / tên / địa chỉ các quán không đổi nên sao, bình luận, list của người dùng nguyên vẹn. Lỗi thì giữ nguyên."""
    job = jobs.get_job(job_id)
    if not job or job.status != "done" or not job.result:
        return Outcome(job_id, False, [], [], note="job không ở trạng thái done")
    before = job.result.places
    if not place_images.is_multi(before):
        return Outcome(job_id, False, before, before, note="video chỉ có một quán, dùng ảnh bìa")
    places = [p.model_copy(deep=True) for p in before]
    try:
        got = place_images.capture_from_url(job.url, job_id, places)
    except Exception as e:  # noqa: BLE001
        log.exception("Chụp lại ảnh cho job %s lỗi", job_id)
        place_images.prune(job_id, {p.image for p in before})
        return Outcome(job_id, False, before, before, note=f"{type(e).__name__}: {e}"[:200])
    if not got:
        place_images.prune(job_id, {p.image for p in before})
        return Outcome(job_id, False, before, before, note="không chụp được khung hình nào")
    jobs.update_job(job_id, "done", result=job.result.model_copy(update={"places": places}))
    place_images.prune(job_id, {p.image for p in places})
    return Outcome(job_id, True, before, places)
