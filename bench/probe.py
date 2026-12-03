"""Chạy pipeline THẬT (như production, có dừng sớm) trên bench/cases.jsonl, chấm điểm theo `truth` và lưu kết quả đầy đủ.

python -m uv run python -m bench.probe [--ids 1,2] [--force-all-tiers] [--out reports/probe-xxx]
python -m uv run python -m bench.probe --rescore docs/eval/2026-12-03-after-fix     # chấm lại kết quả đã lưu, không gọi model

Mỗi case ra một file JSON (metadata, địa điểm, transcript, chi phí, độ trễ, thời gian từng bước) và một bảng tóm tắt
(đúng tên %, đúng địa chỉ %, chi phí, trung vị / p95 thời gian) để so các phương án với nhau. Đáp án nằm trong
`truth` của cases.jsonl (đã xem khung hình); case chưa có đáp án vẫn chạy nhưng không tính điểm.
"""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from bench.score import format_summary, score_case, summarize


def _row(case: dict, rec: dict) -> dict:
    ex = rec.get("extraction") or {}
    truth = (case.get("truth") or {}).get("places") or []
    got = ex.get("places") or []
    return {"id": case["id"], "status": rec.get("status"), "score": score_case(truth, got) if truth else None,
            "cost": ex.get("cost_usd"), "latency": rec.get("latency_s"), "timings": ex.get("timings") or {},
            "tier": ex.get("stopped_at_tier"), "review": ex.get("needs_review"),
            "names": [p.get("name") for p in got]}


def _report(rows: list[dict], out_dir: Path, header: str) -> None:
    lines = [f"# {header}", "", format_summary(summarize(rows)), "",
             "| # | Trạng thái | Tầng | Tên đúng | Địa chỉ đúng | Chi phí | Thời gian | Quán |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        sc = r["score"]
        lines.append(f"| {r['id']} | {r['status']} | {r['tier']} | "
                     f"{f'{sc['name_ok']}/{sc['places']}' if sc else '–'} | "
                     f"{f'{sc['addr_ok']}/{sc['addr_total']}' if sc else '–'} | "
                     f"${r['cost']} | {r['latency']}s | {', '.join(map(str, r['names']))} |")
    text = "\n".join(lines)
    (out_dir / "summary.md").write_text(text, encoding="utf-8")
    print("\n" + text)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="bench/cases.jsonl")
    ap.add_argument("--ids", help="chỉ chạy các id này, ví dụ 1,3")
    ap.add_argument("--force-all-tiers", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--rescore", help="thư mục kết quả đã lưu (case-N.json): chỉ chấm lại, không chạy pipeline")
    a = ap.parse_args()

    rows_in = [json.loads(l) for l in Path(a.cases).read_text(encoding="utf-8").splitlines() if l.strip()]
    if a.ids:
        want = {int(x) for x in a.ids.split(",")}
        rows_in = [r for r in rows_in if r["id"] in want]

    if a.rescore:
        d = Path(a.rescore)
        rows = []
        for r in rows_in:
            f = d / f"case-{r['id']}.json"
            if f.exists():
                rows.append(_row(r, json.loads(f.read_text(encoding="utf-8"))))
        _report(rows, d, f"Chấm lại {d}")
        return

    from app.core import db
    from app.extraction import pipeline

    out_dir = Path(a.out or f"reports/probe-{datetime.now():%Y%m%d-%H%M%S}")
    out_dir.mkdir(parents=True, exist_ok=True)
    db.init_db()
    rows = []
    for r in rows_in:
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
        row = _row(r, rec)
        rows.append(row)
        print(f"#{r['id']} {rec['status']} tier={row['tier']} ${row['cost']} {rec['latency_s']}s "
              f"review={row['review']} places={row['names']} timings={row['timings']} err={rec.get('error')}", flush=True)
    _report(rows, out_dir, f"Probe {datetime.now():%Y-%m-%d %H:%M}")
    print(f"\nKet qua: {out_dir}")


if __name__ == "__main__":
    main()
