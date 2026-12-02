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
