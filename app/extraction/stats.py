"""Số liệu tổng hợp trên bảng jobs / videos cho màn hình admin (module extraction sở hữu hai bảng này)."""
from ..core import db

# Trạng thái cuối của job → nhóm hiển thị. queued / running chưa tính vì chưa có kết quả.
_GROUP = {"done": "done", "partial": "partial", "download_failed": "failed", "error": "error"}


def platform_of(job_ids: list[str]) -> dict[str, str]:
    """job_id → nền tảng (tiktok / youtube / facebook ...). Job chưa có metadata thì không có trong kết quả."""
    out: dict[str, str] = {}
    ids = [i for i in dict.fromkeys(job_ids) if i]
    with db.connect() as conn:
        for k in range(0, len(ids), 500):
            chunk = ids[k:k + 500]
            rows = conn.execute(
                f"SELECT job_id, platform FROM videos WHERE job_id IN ({','.join('?' * len(chunk))})", chunk)
            out.update({r["job_id"]: (r["platform"] or "khac").lower() for r in rows})
    return out


def status_counts(since: str) -> dict:
    """Số job đã kết thúc từ mốc `since` (UTC ISO) theo trạng thái, cùng tỷ lệ done."""
    counts = {"done": 0, "partial": 0, "failed": 0, "error": 0}
    with db.connect() as conn:
        for r in conn.execute("SELECT status, COUNT(*) AS n FROM jobs WHERE created_at >= ? GROUP BY status", (since,)):
            g = _GROUP.get(r["status"])
            if g:
                counts[g] += r["n"]
    total = sum(counts.values())
    return {**counts, "total": total, "done_rate": round(counts["done"] / total, 4) if total else None}
