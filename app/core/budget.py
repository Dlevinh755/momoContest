"""Chi phí gọi model (bảng calls) và mốc ngày dùng cho mọi hạn mức."""
import logging
import math
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from . import db
from .config import get_settings

log = logging.getLogger("uvicorn.error")

# Hàm được gọi sau mỗi cuộc gọi ghi vào calls (admin đăng ký để gửi cảnh báo trước trần). Lỗi trong hook không lan ra.
spend_hook: Callable[[], None] | None = None


def log_call(job_id: str | None, kind: str, model: str, tier: int, cost_usd: float, latency_ms: int,
             ok: bool = True) -> None:
    with db._lock, db.connect() as conn:
        conn.execute(
            "INSERT INTO calls(job_id,kind,model,tier,cost_usd,latency_ms,created_at,ok) VALUES(?,?,?,?,?,?,?,?)",
            (job_id, kind, model, tier, cost_usd, latency_ms, db.now(), int(ok)),
        )
    if spend_hook is not None:
        try:
            spend_hook()
        except Exception:  # cảnh báo không được làm hỏng cuộc gọi đang chạy
            log.exception("spend_hook lỗi")


def local_day() -> str:
    """Ngày hiện tại theo giờ địa phương (TZ_OFFSET_HOURS), dạng YYYY-MM-DD."""
    off = timedelta(hours=get_settings().tz_offset_hours)
    return (datetime.now(timezone.utc) + off).date().isoformat()


def day_start_utc() -> str:
    """Mốc 0h hôm nay theo giờ địa phương (TZ_OFFSET_HOURS), đổi ra UTC ISO để so với created_at."""
    off = timedelta(hours=get_settings().tz_offset_hours)
    local = datetime.now(timezone.utc) + off
    start_local = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return (start_local - off).isoformat()


def window_start(days: int) -> str:
    """Mốc đầu của cửa sổ `days` ngày gần nhất (gồm hôm nay), UTC ISO."""
    return (datetime.fromisoformat(day_start_utc()) - timedelta(days=days - 1)).isoformat()


def spent_today() -> float:
    """Tổng chi phí gọi model từ 0h hôm nay (bảng calls)."""
    with db.connect() as conn:
        row = conn.execute("SELECT COALESCE(SUM(cost_usd),0) AS s FROM calls WHERE created_at >= ?",
                           (day_start_utc(),)).fetchone()
    return float(row["s"])


def over_budget() -> bool:
    b = get_settings().daily_budget_usd
    return b > 0 and spent_today() >= b


def warn_state() -> dict:
    """Mức chi hôm nay so với trần: `warn` khi chi ≥ BUDGET_WARN_RATIO × trần (gồm cả khi đã chạm trần)."""
    s = get_settings()
    cap, spent = s.daily_budget_usd, spent_today()
    over = cap > 0 and spent >= cap
    warn = cap > 0 and (over or spent >= cap * s.budget_warn_ratio)
    return {"today": round(spent, 6), "daily_cap": cap, "warn_ratio": s.budget_warn_ratio,
            "warn": warn, "over": over}


def _p95(values: list[int]) -> int | None:
    if not values:
        return None
    v = sorted(values)
    return v[max(0, math.ceil(0.95 * len(v)) - 1)]  # nearest-rank


def spend_summary(days: int = 7, platform_of: Callable[[list[str]], dict[str, str]] | None = None) -> dict:
    """Số liệu chi phí / chất lượng gọi model cho màn hình admin trong `days` ngày gần nhất.

    `platform_of(job_ids)` (do module extraction cung cấp) trả job_id → nền tảng; không truyền thì bỏ phần theo nền tảng.
    Mọi số đều đo từ bảng calls, không có số mục tiêu.
    """
    s = get_settings()
    mod = f"{s.tz_offset_hours:+d} hours"
    since = window_start(days)
    with db.connect() as conn:
        daily = [dict(r) for r in conn.execute(
            "SELECT date(created_at, ?) AS day, ROUND(COALESCE(SUM(cost_usd),0), 6) AS cost, COUNT(*) AS calls "
            "FROM calls WHERE created_at >= ? GROUP BY day ORDER BY day DESC", (mod, since))]
        by_tier = [dict(r) for r in conn.execute(
            "SELECT tier, ROUND(COALESCE(SUM(cost_usd),0), 6) AS cost, COUNT(*) AS calls "
            "FROM calls WHERE created_at >= ? GROUP BY tier ORDER BY tier", (since,))]
        kinds: dict[str, dict] = {}
        lat: dict[str, list[int]] = {}
        for r in conn.execute(
                "SELECT kind, ok, cost_usd, latency_ms FROM calls WHERE created_at >= ?", (since,)):
            k = kinds.setdefault(r["kind"], {"kind": r["kind"], "cost": 0.0, "calls": 0, "errors": 0})
            k["calls"] += 1
            k["cost"] += r["cost_usd"] or 0.0
            if r["ok"]:
                if r["latency_ms"] is not None:
                    lat.setdefault(r["kind"], []).append(r["latency_ms"])
            else:
                k["errors"] += 1
        per_job = conn.execute(
            "SELECT job_id, COALESCE(SUM(cost_usd),0) AS cost, COUNT(*) AS calls FROM calls "
            "WHERE created_at >= ? AND job_id IS NOT NULL GROUP BY job_id", (since,)).fetchall()
        no_job = conn.execute(
            "SELECT COALESCE(SUM(cost_usd),0), COUNT(*) FROM calls WHERE created_at >= ? AND job_id IS NULL",
            (since,)).fetchone()
        total = conn.execute("SELECT COALESCE(SUM(cost_usd),0) FROM calls").fetchone()[0]

    by_kind = []
    for k in sorted(kinds.values(), key=lambda k: -k["cost"]):
        ms = lat.get(k["kind"], [])
        by_kind.append({**k, "cost": round(k["cost"], 6),
                        "error_rate": round(k["errors"] / k["calls"], 4),
                        "avg_ms": round(sum(ms) / len(ms)) if ms else None, "p95_ms": _p95(ms)})
    n_calls = sum(k["calls"] for k in kinds.values())
    n_err = sum(k["errors"] for k in kinds.values())

    by_platform = None
    if platform_of is not None:
        plat = platform_of([r["job_id"] for r in per_job])
        agg: dict[str, dict] = {}
        for r in per_job:
            p = agg.setdefault(plat.get(r["job_id"], "khac"), {"platform": plat.get(r["job_id"], "khac"),
                                                             "cost": 0.0, "calls": 0, "jobs": 0})
            p["cost"] += r["cost"]
            p["calls"] += r["calls"]
            p["jobs"] += 1
        # tìm kiếm / embedding không gắn với video nào
        if no_job[1]:
            agg["khong_gan_video"] = {"platform": "khong_gan_video", "cost": no_job[0], "calls": no_job[1], "jobs": 0}
        by_platform = [{**p, "cost": round(p["cost"], 6)} for p in sorted(agg.values(), key=lambda p: -p["cost"])]

    w = warn_state()
    return {"today": w["today"], "daily_cap": s.daily_budget_usd, "total": round(float(total), 6),
            "days": days, "daily": daily, "by_kind": by_kind, "by_tier": by_tier, "by_platform": by_platform,
            "calls": n_calls, "errors": n_err, "error_rate": round(n_err / n_calls, 4) if n_calls else None,
            "warn_ratio": w["warn_ratio"], "warn": w["warn"], "over": w["over"]}
