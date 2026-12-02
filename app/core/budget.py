"""Chi phí gọi model (bảng calls) và mốc ngày dùng cho mọi hạn mức."""
from datetime import datetime, timedelta, timezone

from . import db
from .config import get_settings


def log_call(job_id: str | None, kind: str, model: str, tier: int, cost_usd: float, latency_ms: int) -> None:
    with db._lock, db.connect() as conn:
        conn.execute(
            "INSERT INTO calls(job_id,kind,model,tier,cost_usd,latency_ms,created_at) VALUES(?,?,?,?,?,?,?)",
            (job_id, kind, model, tier, cost_usd, latency_ms, db.now()),
        )


def day_start_utc() -> str:
    """Mốc 0h hôm nay theo giờ địa phương (TZ_OFFSET_HOURS), đổi ra UTC ISO để so với created_at."""
    off = timedelta(hours=get_settings().tz_offset_hours)
    local = datetime.now(timezone.utc) + off
    start_local = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return (start_local - off).isoformat()


def spent_today() -> float:
    """Tổng chi phí gọi model từ 0h hôm nay (bảng calls)."""
    with db.connect() as conn:
        row = conn.execute("SELECT COALESCE(SUM(cost_usd),0) AS s FROM calls WHERE created_at >= ?",
                           (day_start_utc(),)).fetchone()
    return float(row["s"])


def over_budget() -> bool:
    b = get_settings().daily_budget_usd
    return b > 0 and spent_today() >= b


def spend_summary(days: int = 7) -> dict:
    """Số liệu chi phí gọi model cho màn hình admin: hôm nay, theo ngày, theo loại, tổng."""
    s = get_settings()
    mod = f"{s.tz_offset_hours:+d} hours"
    since = (datetime.fromisoformat(day_start_utc()) - timedelta(days=days - 1)).isoformat()
    with db.connect() as conn:
        daily = [dict(r) for r in conn.execute(
            "SELECT date(created_at, ?) AS day, ROUND(COALESCE(SUM(cost_usd),0), 6) AS cost, COUNT(*) AS calls "
            "FROM calls WHERE created_at >= ? GROUP BY day ORDER BY day DESC", (mod, since))]
        by_kind = [dict(r) for r in conn.execute(
            "SELECT kind, ROUND(COALESCE(SUM(cost_usd),0), 6) AS cost, COUNT(*) AS calls "
            "FROM calls WHERE created_at >= ? GROUP BY kind ORDER BY cost DESC", (since,))]
        total = conn.execute("SELECT COALESCE(SUM(cost_usd),0) FROM calls").fetchone()[0]
    return {"today": round(spent_today(), 6), "daily_cap": s.daily_budget_usd, "total": round(float(total), 6),
            "days": days, "daily": daily, "by_kind": by_kind}
