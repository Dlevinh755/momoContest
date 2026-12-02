"""Benchmark pipeline trên bench/testset.jsonl.

uv run python -m bench.run                      # chạy như production (có dừng sớm)
uv run python -m bench.run --force-all-tiers    # luôn chạy đủ 3 tầng
uv run python -m bench.run --llm google/gemini-2.5-flash-lite --asr openai/whisper-large-v3
"""
import argparse
import json
import statistics
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from rapidfuzz import fuzz

from app.core import db
from app.extraction import pipeline
from app.core.config import get_settings
from app.places.resolver import norm

NAME_OK = 85  # ngưỡng fuzzy (0-100) để coi là đúng tên quán


def load(path: Path) -> list[dict]:
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    return [r for r in rows if r.get("url")]


def score(expected: list[dict], got: list) -> tuple[int, int, int]:
    """(số quán đúng tên, số quán đúng quận/huyện, tổng số quán kỳ vọng)."""
    name_ok = dist_ok = 0
    for e in expected:
        best = max(got, key=lambda p: fuzz.token_set_ratio(norm(e["name"]), norm(p.name)), default=None)
        if best and fuzz.token_set_ratio(norm(e["name"]), norm(best.name)) >= NAME_OK:
            name_ok += 1
            hay = norm(" ".join(filter(None, [best.district, best.address, best.resolved_address])))
            if e.get("district") and norm(e["district"]) in hay:
                dist_ok += 1
    return name_ok, dist_ok, len(expected)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--testset", default="bench/testset.jsonl")
    ap.add_argument("--force-all-tiers", action="store_true")
    ap.add_argument("--llm")
    ap.add_argument("--asr")
    a = ap.parse_args()

    db.init_db()
    rows = load(Path(a.testset))
    if not rows:
        raise SystemExit("testset.jsonl chưa có dòng nào có url. Điền link + nhãn trước.")

    lines, tiers, costs, lats = [], Counter(), [], []
    tot_name = tot_dist = tot = 0
    for r in rows:
        t0 = time.monotonic()
        try:
            out = pipeline.run_tiers(r["url"], force_all=a.force_all_tiers, llm_model=a.llm, asr_model=a.asr)
            ex, status = out.extraction, out.status
        except Exception as e:  # noqa: BLE001
            lines.append(f"| {r['kind']} | {r['url'][:50]} | lỗi: {type(e).__name__} | | | |")
            tot += len(r["places"])
            continue
        lat = time.monotonic() - t0
        n, d, k = score(r["places"], ex.places)
        tot_name, tot_dist, tot = tot_name + n, tot_dist + d, tot + k
        tiers[ex.stopped_at_tier] += 1
        costs.append(ex.cost_usd)
        lats.append(lat)
        lines.append(f"| {r['kind']} | {r['url'][:50]} | {status} / tầng {ex.stopped_at_tier} | {n}/{k} tên, {d}/{k} quận "
                     f"| ${ex.cost_usd:.5f} | {lat:.0f}s |")

    s = get_settings()
    report = [
        f"# Benchmark {datetime.now():%Y-%m-%d %H:%M}",
        f"LLM `{a.llm or s.llm_model}` · ASR `{a.asr or s.asr_model}` · resolver `{s.resolver}` · "
        f"{'đủ 3 tầng' if a.force_all_tiers else 'dừng sớm'}",
        "",
        f"- Đúng tên quán: **{tot_name}/{tot}** ({tot_name / max(tot, 1):.0%}) — mục tiêu ≥ 90%",
        f"- Đúng quận/huyện: **{tot_dist}/{tot}** ({tot_dist / max(tot, 1):.0%}) — mục tiêu ≥ 80%",
        f"- Dừng ở tầng: {dict(sorted(tiers.items()))}",
        f"- Chi phí TB / video: ${statistics.mean(costs) if costs else 0:.5f} — mục tiêu ≤ $0.001",
        f"- Độ trễ TB: {statistics.mean(lats) if lats else 0:.1f}s",
        "",
        "| Loại | URL | Trạng thái | Kết quả | Chi phí | Thời gian |",
        "|---|---|---|---|---|---|",
        *lines,
    ]
    out_dir = Path("reports")
    out_dir.mkdir(exist_ok=True)
    path = out_dir / f"bench-{datetime.now():%Y%m%d-%H%M%S}.md"
    path.write_text("\n".join(report), encoding="utf-8")
    print("\n".join(report[:9]))
    print(f"\nBáo cáo: {path}")


if __name__ == "__main__":
    main()
