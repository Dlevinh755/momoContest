"""Đọc lại tên / địa chỉ / giờ mở cửa từ vài ảnh độ phân giải cao, độc lập với lần đọc ở tầng 3.

Địa chỉ chỉ có trên hình là chỗ sai nhiều nhất (chữ nhỏ / cách điệu: "Hoà Hảo" đọc thành "Hồ Hảo Hớn", "Diên Hồng" thành
"Điện Hồng"), và kết quả dao động giữa các lần chạy. Lần đọc thứ hai KHÔNG được cho xem kết quả lần đầu (tránh model
chỉ xác nhận lại): chỉ nhận tên quán + mốc thời gian gần đúng. Hai lần khớp thì tin; khác nhau thì lấy lần có độ tin cậy
cao hơn, hạ confidence và đánh dấu needs_review để người dùng kiểm tra.
"""
import json
import logging
import math
import re
from pathlib import Path

from rapidfuzz import fuzz

from ..core import openrouter
from ..places.resolver import norm
from .schema import Place

log = logging.getLogger("uvicorn.error")

STREET_SAME = 88      # fuzz.token_set_ratio tối thiểu của tên đường để coi hai lần đọc là một
DISAGREE_CAP = 0.7    # hai lần đọc khác nhau: confidence không vượt mức này

SYSTEM = """Bạn đọc CHỮ HIỆN TRÊN HÌNH trong các khung ảnh của một video review quán ăn Việt Nam.
Với mỗi quán trong danh sách, tìm chữ ghi địa chỉ, giờ mở cửa (và tên quán nếu có) rồi CHÉP LẠI ĐÚNG TỪNG KÝ TỰ,
giữ nguyên dấu tiếng Việt và số nhà; không đoán, không sửa cho "hợp lý". Không thấy chữ thì để null.
Chỉ trả về MỘT object JSON, không thêm chữ nào khác:
{"places": [{"i": number, "name": string|null, "address": string|null, "opening_hours": string|null,
             "confidence": number}]}   // i = số thứ tự quán trong danh sách; confidence 0..1 là độ chắc của chữ đọc được"""

_TS = re.compile(r"^(?:(\d+):)?(\d{1,2}):(\d{2})$")
_HOUSE = re.compile(r"\d+[a-z]?(?:\s*/\s*\d+[a-z]?)*", re.I)
_ADMIN = re.compile(r"\b(?:p|f|phuong|quan|q|duong|so)\b\.?")


def needs_verify(p: Place) -> bool:
    """Quán có địa chỉ lấy từ chữ trên hình (không phải từ caption) thì đọc lại."""
    return bool(p.name and (p.address or "").strip() and "onscreen" in p.evidence and "caption" not in p.evidence)


def parse_ts(ts: str) -> float | None:
    m = _TS.match((ts or "").strip())
    if not m:
        return None
    return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))


def _fmt(t: float) -> str:
    return f"{int(t) // 60:02d}:{int(t) % 60:02d}"


def pick_times(places: list[Place], duration: float | None, max_frames: int) -> list[float]:
    """Mốc thời gian cần lấy ảnh: quanh `timestamps` mà tầng 3 trả về (±1,5s vì mốc chỉ gần đúng); quán không có mốc
    thì lấy những giây cuối video (nơi địa chỉ hay hiện). Quá `max_frames` thì lấy đều."""
    last = math.floor(max((duration or 0) - 0.2, 0) * 2) / 2     # mốc cuối hợp lệ (bội của 0,5s, trước hết video)
    times: set[float] = set()
    for p in places:
        if not needs_verify(p):
            continue
        base = [t for t in (parse_ts(x) for x in p.timestamps[:2]) if t is not None]
        if not base and duration:
            base = [max(duration - 1.5, 0)]
        for t in base:
            for d in (-1.5, 0.0, 1.5):
                x = round(max(t + d, 0) * 2) / 2               # làm tròn 0,5s để bỏ khung trùng
                times.add(min(x, last) if duration else x)
    ordered = sorted(times)
    if len(ordered) > max_frames > 0:
        step = (len(ordered) - 1) / (max_frames - 1) if max_frames > 1 else 0
        ordered = [ordered[round(i * step)] for i in range(max_frames)]
    return ordered


def build_user(places: list[Place], times: list[float]) -> str:
    items = [{"i": i, "name": p.name, "xuat_hien_khoang": [x for x in p.timestamps[:2]] or None}
             for i, p in enumerate(places) if needs_verify(p)]
    frames = [f"khung {i + 1}: {_fmt(t)}" for i, t in enumerate(times)]
    return ("## QUÁN CẦN ĐỌC\n" + json.dumps(items, ensure_ascii=False) +
            "\n## CÁC KHUNG ẢNH (theo thứ tự đính kèm)\n" + "; ".join(frames))


def parse_reads(text: str) -> dict[int, dict]:
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    a, b = t.find("{"), t.rfind("}")
    if a == -1 or b == -1:
        raise ValueError("không có JSON")
    out = {}
    for r in json.loads(t[a:b + 1]).get("places", []):
        try:
            out[int(r["i"])] = r
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _houses(addr: str | None) -> set[str]:
    return {re.sub(r"\s+", "", m.group(0)).lower() for m in _HOUSE.finditer(norm(addr))}


def _street(addr: str | None) -> str:
    return _ADMIN.sub(" ", _HOUSE.sub(" ", norm(addr), count=1)).strip()


def same_address(a: str | None, b: str | None) -> bool:
    """Số nhà trùng (khi cả hai có số) VÀ tên đường giống; bỏ qua dấu và phần phường / quận dư."""
    ha, hb = _houses(a), _houses(b)
    if ha and hb and not (ha & hb):
        return False
    return fuzz.token_set_ratio(_street(a), _street(b)) >= STREET_SAME


def apply_reads(places: list[Place], reads: dict[int, dict]) -> tuple[int, int]:
    """Cập nhật `places` tại chỗ. → (số quán đọc khớp, số quán đọc khác nhau)."""
    agree = disagree = 0
    for i, r in reads.items():
        if not (0 <= i < len(places)) or not needs_verify(places[i]):
            continue
        p = places[i]
        addr = (r.get("address") or "").strip()
        if not addr:
            continue                                   # lần hai không thấy chữ: không có gì để so
        if not p.opening_hours and r.get("opening_hours"):
            p.opening_hours = str(r["opening_hours"]).strip() or None
        if same_address(p.address, addr):
            agree += 1
            continue
        disagree += 1
        try:
            conf2 = float(r.get("confidence") or 0)
        except (TypeError, ValueError):
            conf2 = 0.0
        if conf2 > p.confidence:
            p.address = addr
        p.confidence = min(p.confidence, DISAGREE_CAP)
    return agree, disagree


def verify(video: Path, places: list[Place], duration: float | None, *, height: int, max_frames: int,
           model: str | None, job_id: str | None, extract_frames) -> tuple[int, int, float]:
    """Đọc lại địa chỉ các quán trong `places` (sửa tại chỗ). → (khớp, khác nhau, chi phí). Không có gì để đọc thì
    không gọi model. `extract_frames` truyền vào (fetch.extract_frames) để test không cần ffmpeg."""
    times = pick_times(places, duration, max_frames)
    if not times:
        return 0, 0, 0.0
    got = extract_frames(video, times, height)     # [(mốc, ảnh)]: mốc lỗi đã bị bỏ, nhãn khung vẫn đúng
    if not got:
        return 0, 0, 0.0
    res = openrouter.chat(SYSTEM, build_user(places, [t for t, _ in got]), images=[f for _, f in got],
                          model=model, job_id=job_id, tier=3)
    agree, disagree = apply_reads(places, parse_reads(res.text))
    return agree, disagree, res.cost_usd
