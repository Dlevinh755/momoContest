"""Chấm điểm kết quả pipeline theo đáp án (`truth`) trong bench/cases.jsonl.

Tên: khớp mờ (rapidfuzz token_set_ratio ≥ NAME_OK trên tên đã bỏ dấu), lấy ứng viên khớp nhất.
Địa chỉ: đúng khi số nhà của đáp án xuất hiện trong địa chỉ pipeline VÀ tên đường giống (≥ STREET_OK). Đáp án có
nhiều chi nhánh ("CN1: ...; CN2: ...") thì khớp một chi nhánh là đủ. Quán đáp án không có địa chỉ thì không tính.
"""
import math
import re
import statistics

from rapidfuzz import fuzz

from app.places.resolver import norm

NAME_OK = 85
STREET_OK = 85
_HOUSE = re.compile(r"\d+[a-z]?(?:\s*/\s*\d+[a-z]?)*", re.I)
_BRANCH = re.compile(r";|\bCN\s*\d\s*:", re.I)


def _name(s: str) -> str:
    """Đáp án hay kèm chú thích trong ngoặc: bỏ đi."""
    return norm(re.split(r"\s*\(", s or "")[0])


def _houses(addr: str | None) -> set[str]:
    return {re.sub(r"\s+", "", m.group(0)).lower() for m in _HOUSE.finditer(norm(addr))}


def _street(addr: str | None) -> str:
    """Bỏ số nhà, tiền tố hành chính; giữ tên đường (và phần còn lại, token_set lo phần dư)."""
    t = _HOUSE.sub(" ", norm(addr), count=1)
    return re.sub(r"\b(?:p|f|phuong|quan|q|duong|so|cn\d?)\b\.?", " ", t).strip()


def address_ok(truth_addr: str | None, got_addr: str | None) -> bool:
    if not truth_addr or not got_addr:
        return False
    got_houses = _houses(got_addr)
    for variant in filter(None, (v.strip() for v in _BRANCH.split(truth_addr))):
        m = _HOUSE.search(norm(variant))
        if not m:
            continue
        house = re.sub(r"\s+", "", m.group(0)).lower()
        if house in got_houses and fuzz.token_set_ratio(_street(variant), _street(got_addr)) >= STREET_OK:
            return True
    return False


def score_case(truth_places: list[dict], got_places: list[dict]) -> dict:
    """→ {places, name_ok, addr_total, addr_ok, got}. `got_places` là danh sách dict Place của pipeline."""
    name_ok = addr_total = addr_ok = 0
    for t in truth_places:
        best = max(got_places, key=lambda p: fuzz.token_set_ratio(_name(t["name"]), norm(p.get("name"))), default=None)
        if best and fuzz.token_set_ratio(_name(t["name"]), norm(best.get("name"))) >= NAME_OK:
            name_ok += 1
        if t.get("address"):
            addr_total += 1
            # địa chỉ có thể nằm ở mục khác của cùng quán (pipeline tách vụn): xét mọi mục có tên khớp, hoặc mục tốt nhất
            cands = [p for p in got_places
                     if fuzz.token_set_ratio(_name(t["name"]), norm(p.get("name"))) >= NAME_OK] or ([best] if best else [])
            if any(address_ok(t["address"], p.get("address")) for p in cands):
                addr_ok += 1
    # quán thừa: mục pipeline trả mà không khớp tên quán nào trong đáp án (quán bịa / mục vụn). Pipeline lưu thẳng vào thư
    # viện người dùng nên quán thừa gây hại hơn một địa chỉ thiếu; đây là thước đo độ chính xác (precision) còn thiếu.
    extra = sum(1 for p in got_places if not any(
        fuzz.token_set_ratio(_name(t["name"]), norm(p.get("name"))) >= NAME_OK for t in truth_places))
    return {"places": len(truth_places), "name_ok": name_ok, "addr_total": addr_total, "addr_ok": addr_ok,
            "got": len(got_places), "extra": extra}


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank: với vài điểm dữ liệu, p95 chính là giá trị lớn nhất."""
    if not values:
        return 0.0
    v = sorted(values)
    return v[max(0, math.ceil(q * len(v)) - 1)]


def summarize(rows: list[dict]) -> dict:
    """rows: mỗi case {id, status, score|None, cost, latency, timings}."""
    ok = [r for r in rows if r.get("score") and r.get("status") == "done"]   # video lỗi tải không tính vào độ chính xác
    places = sum(r["score"]["places"] for r in ok)
    names = sum(r["score"]["name_ok"] for r in ok)
    addr_total = sum(r["score"]["addr_total"] for r in ok)
    addrs = sum(r["score"]["addr_ok"] for r in ok)
    extra = sum(r["score"].get("extra", 0) for r in ok)
    done = [r for r in rows if r.get("status") == "done"]
    costs = [r["cost"] for r in done if r.get("cost") is not None]
    lats = [r["latency"] for r in done if r.get("latency") is not None]
    steps: dict[str, list[float]] = {}
    for r in done:
        for k, v in (r.get("timings") or {}).items():
            steps.setdefault(k, []).append(v)
    return {
        "cases": len(rows), "done": len(done), "failed": len(rows) - len(done),
        "places": places, "name_ok": names, "name_pct": round(100 * names / places, 1) if places else None,
        "addr_total": addr_total, "addr_ok": addrs, "extra": extra,
        "addr_pct": round(100 * addrs / addr_total, 1) if addr_total else None,
        "cost_mean": round(statistics.mean(costs), 5) if costs else None, "cost_max": max(costs, default=None),
        "lat_median": round(statistics.median(lats), 1) if lats else None, "lat_p95": percentile(lats, 0.95) or None,
        "lat_mean": round(statistics.mean(lats), 1) if lats else None,
        "step_mean_s": {k: round(statistics.mean(v), 1) for k, v in sorted(steps.items())},
    }


def format_summary(s: dict) -> str:
    def pct(a, b, p):
        return f"{a}/{b} ({p}%)" if b else "–"
    lines = [
        f"- Video xử lý được: {s['done']}/{s['cases']} (lỗi tải/không hỗ trợ: {s['failed']})",
        f"- Đúng tên: {pct(s['name_ok'], s['places'], s['name_pct'])} — mục tiêu ≥ 90%",
        f"- Đúng địa chỉ: {pct(s['addr_ok'], s['addr_total'], s['addr_pct'])} — mục tiêu ≥ 80%",
        f"- Quán thừa (không có trong đáp án): {s['extra']} — càng ít càng tốt",
        f"- Chi phí TB / lớn nhất: ${s['cost_mean']} / ${s['cost_max']} — trần ${0.003}",
        f"- Thời gian trung vị / p95 / TB: {s['lat_median']}s / {s['lat_p95']}s / {s['lat_mean']}s — p95 ≤ 60s",
        f"- Thời gian TB từng bước (s): {s['step_mean_s']}",
    ]
    return "\n".join(lines)
