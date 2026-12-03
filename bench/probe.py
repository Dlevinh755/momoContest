"""Chạy pipeline THẬT (như production, có dừng sớm) trên bench/cases.jsonl và lưu kết quả đầy đủ để đánh giá.

python -m uv run python -m bench.probe [--ids 1,2] [--force-all-tiers] [--out reports/probe-xxx]

Khác bench.run: không cần nhãn đúng/sai viết sẵn. Mỗi case ra một file JSON (metadata, địa điểm, transcript, chi phí
từng lần gọi model, độ trễ) để người xem đối chiếu với video rồi ghi nhận xét vào docs/pipeline-eval-*.md.
"""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from app.core import db
from app.extraction import pipeline


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="bench/cases.jsonl")
    ap.add_argument("--ids", help="chỉ chạy các id này, ví dụ 1,3")
    ap.add_argument("--force-all-tiers", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()

    rows = [json.loads(l) for l in Path(a.cases).read_text(encoding="utf-8").splitlines() if l.strip()]
    if a.ids:
        want = {int(x) for x in a.ids.split(",")}
        rows = [r for r in rows if r["id"] in want]
    out_dir = Path(a.out or f"reports/probe-{datetime.now():%Y%m%d-%H%M%S}")
    out_dir.mkdir(parents=True, exist_ok=True)

    db.init_db()
    for r in rows:
        t0 = time.monotonic()
        rec = {"case": r, "force_all": a.force_all_tiers}
        try:
            out = pipeline.run_tiers(r["url"], force_all=a.force_all_tiers)
            rec.update(status=out.status, error=out.error, meta={k: v for k, v in out.meta.items() if k != "_info"},
                       extraction=out.extraction.model_dump())
        except Exception as e:  # noqa: BLE001
            rec.update(status="exception", error=f"{type(e).__name__}: {e}"[:1500])
        rec["latency_s"] = round(time.monotonic() - t0, 1)
        (out_dir / f"case-{r['id']}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        ex = rec.get("extraction") or {}
        names = [p.get("name") for p in ex.get("places", [])]
        print(f"#{r['id']} {rec['status']} tier={ex.get('stopped_at_tier')} ${ex.get('cost_usd')} "
              f"{rec['latency_s']}s review={ex.get('needs_review')} places={names} err={rec.get('error')}", flush=True)
    print(f"\nKết quả: {out_dir}")


if __name__ == "__main__":
    main()
