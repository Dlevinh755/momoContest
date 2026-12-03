"""Chia video dài (nhiều quán) thành các đoạn gối nhau để mỗi đoạn có đủ khung hình và lời nói riêng.

Một lời gọi cho cả video dài bị giới hạn MAX_FRAMES: video 76s chỉ còn ~1 khung mỗi 2s, địa chỉ hiện vài giây nên hay bị
bỏ sót hoặc đọc cắt dở (docs/pipeline-eval-2026-12-03.md, F6). Chia đoạn thì mỗi đoạn dùng trọn MAX_FRAMES, các lời gọi chạy
song song nên không chậm thêm, tổng token xấp xỉ cũ (mỗi khung vẫn chỉ gửi một lần, trừ phần gối nhau).
"""
import re

from rapidfuzz import fuzz

from ..places import shared
from ..places.resolver import norm
from .schema import Place

NAME_SAME = 92        # fuzz.token_set_ratio tối thiểu để hai mục (từ hai đoạn) có thể là cùng một quán


def plan_windows(duration: float | None, min_s: float, chunk_s: float, overlap_s: float) -> list[tuple[float, float]]:
    """[] khi video không cần chia (ngắn hơn min_s hoặc không biết độ dài). Đoạn cuối không để quá ngắn: nếu phần dư
    < nửa đoạn thì gộp vào đoạn trước."""
    if not duration or duration <= min_s or chunk_s <= overlap_s:
        return []
    step = chunk_s - overlap_s
    out, start = [], 0.0
    while True:
        end = min(start + chunk_s, duration)
        if duration - end < chunk_s / 2 and end < duration:      # phần dư ngắn: kéo dài đoạn này tới hết video
            end = duration
        out.append((round(start, 2), round(end, 2)))
        if end >= duration:
            return out
        start += step


_TS = re.compile(r"^(?:(\d+):)?(\d{1,2}):(\d{2})$")


def shift_timestamp(ts: str, offset: float) -> str:
    m = _TS.match((ts or "").strip())
    if not m:
        return ts
    t = int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(offset)
    return f"{t // 60:02d}:{t % 60:02d}"


def shift_places(places: list[Place], offset: float) -> list[Place]:
    """Mốc `timestamps` model trả tính từ đầu đoạn: đổi thành mốc của cả video."""
    for p in places:
        p.timestamps = [shift_timestamp(t, offset) for t in p.timestamps]
    return places


def _key(name: str) -> str:
    """Tên chuẩn hoá bỏ dấu câu: "Yabai-Ten Ramen" và "Yabai Ten Ramen" là một."""
    return re.sub(r"[^\w\s]", " ", norm(name)).strip()


def _same_place(a: Place, b: Place) -> bool:
    if not a.name or not b.name:
        return False
    if fuzz.token_set_ratio(_key(a.name), _key(b.name)) < NAME_SAME:
        return False
    ha, hb = shared.house_number(a.address), shared.house_number(b.address)
    if ha and hb and ha != hb:
        return False                                  # cùng tên, khác số nhà: hai chi nhánh
    if shared.is_generic(a.name) and not (ha and hb):
        return False                                  # tên quá chung ("Cơm tấm") mà không có số nhà để chắc chắn
    return True


def _union(a: list, b: list) -> list:
    out = list(a)
    seen = {str(x).lower() for x in out}
    for x in b:
        if str(x).lower() not in seen:
            out.append(x)
            seen.add(str(x).lower())
    return out


def _merge_two(keep: Place, other: Place) -> Place:
    best, rest = (keep, other) if keep.confidence >= other.confidence else (other, keep)
    out = best.model_copy(deep=True)
    for f in ("address", "district", "city", "price_range", "price_min", "price_max", "opening_hours", "review",
              "category"):
        if getattr(out, f) in (None, "") and getattr(rest, f) not in (None, ""):
            setattr(out, f, getattr(rest, f))
    out.dishes = _union(out.dishes, rest.dishes)
    out.vibe_tags = _union(out.vibe_tags, rest.vibe_tags)[:5]
    out.timestamps = _union(out.timestamps, rest.timestamps)
    out.evidence = _union(out.evidence, rest.evidence)
    return out


def merge_windows(per_window: list[list[Place]]) -> list[Place]:
    """Gộp kết quả các đoạn theo thứ tự xuất hiện; cùng một quán nằm vắt qua ranh giới (hoặc thấy ở hai đoạn gối nhau) chỉ
    còn một mục, giữ bản tự tin hơn và bổ sung trường còn thiếu từ bản kia."""
    merged: list[Place] = []
    for places in per_window:
        for p in places:
            if not p.name:
                continue
            for i, m in enumerate(merged):
                if _same_place(m, p):
                    merged[i] = _merge_two(m, p)
                    break
            else:
                merged.append(p.model_copy(deep=True))
    return merged
