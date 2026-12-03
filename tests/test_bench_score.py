"""Bộ chấm điểm của bench (bench/score.py) và bộ đo thời gian của pipeline."""
import time

import pytest

from app.extraction import pipeline
from bench.score import address_ok, percentile, score_case, summarize


@pytest.mark.parametrize("truth,got,ok", [
    ("263 Nguyễn Tri Phương, P. Diên Hồng", "263 Nguyễn Tri Phương, P. Diên Hồng", True),
    ("263 Nguyễn Tri Phương, P. Diên Hồng", "263 Nguyen Tri Phuong", True),                  # không dấu, thiếu phường
    ("1119 Hoàng Sa, P. Nhiêu Lộc", "1119 Hoàng Sa", True),
    ("494/28 Hoà Hảo, F.8, Q.10", "454/28 Hồ Hảo Hớn", False),                              # sai số nhà và tên đường
    ("350 Hoà Hảo, F.8, Q.10", "350 Hồ Hảo Hớn", False),                                    # đúng số nhà, sai tên đường
    ("15C Lê Thánh Tôn, P. Sài Gòn", "15C Lê Thánh Tôn", True),
    ("CN1: 45d/5 Đường D5; CN2: 407/4 Sư Vạn Hạnh", "407/4 Sư Vạn Hạnh, P. Hoà Hưng (CN2); CN1: 45d/5 Đường D5", True),
    ("CN1: 45d/5 Đường D5; CN2: 407/4 Sư Vạn Hạnh", "407/4 Sư Vạn Hạnh", True),             # một chi nhánh là đủ
    ("263 Nguyễn Tri Phương", None, False),
])
def test_address_ok(truth, got, ok):
    assert address_ok(truth, got) is ok


def test_score_case_counts_names_and_addresses():
    truth = [{"name": "Hancook Korean Fast Food", "address": "263 Nguyễn Tri Phương"},
             {"name": "Bún riêu cay Mận (tên cách điệu)", "address": "350 Hoà Hảo"},
             {"name": "Quán không địa chỉ"}]
    got = [{"name": "Hankook Korean Fast Food", "address": "263 Nguyễn Tri Phương, P. Diên Hồng"},
           {"name": "Bún Riêu Cay Mận", "address": "350 Hồ Hảo Hớn"}]
    s = score_case(truth, got)
    assert s == {"places": 3, "name_ok": 2, "addr_total": 2, "addr_ok": 1, "got": 2, "extra": 0}


def test_score_uses_any_fragment_with_matching_name():
    truth = [{"name": "Cơm Tấm Nga", "address": "746 Sư Vạn Hạnh"}]
    got = [{"name": "Cơm Tấm Nga", "address": None}, {"name": "Cơm Tấm Nga", "address": "746 Sư Vạn Hạnh"}]
    assert score_case(truth, got)["addr_ok"] == 1


def test_percentile_is_nearest_rank():
    assert percentile([10, 20, 30, 40, 50, 60], 0.95) == 60 and percentile([], 0.95) == 0.0
    assert percentile([5.0], 0.5) == 5.0


def test_summarize_aggregates_rows():
    rows = [
        {"id": 1, "status": "done", "score": {"places": 1, "name_ok": 1, "addr_total": 1, "addr_ok": 1, "got": 1},
         "cost": 0.001, "latency": 20.0, "timings": {"asr": 4.0, "llm3": 10.0}},
        {"id": 2, "status": "done", "score": {"places": 2, "name_ok": 1, "addr_total": 2, "addr_ok": 0, "got": 2},
         "cost": 0.003, "latency": 40.0, "timings": {"asr": 6.0, "llm3": 14.0}},
        {"id": 3, "status": "download_failed", "score": None, "cost": 0.0, "latency": 9.0, "timings": {}},
    ]
    s = summarize(rows)
    assert (s["places"], s["name_ok"], s["addr_total"], s["addr_ok"]) == (3, 2, 3, 1)
    assert s["failed"] == 1 and s["cost_max"] == 0.003 and s["lat_median"] == 30.0 and s["lat_p95"] == 40.0
    assert s["step_mean_s"] == {"asr": 5.0, "llm3": 12.0}


def test_timed_accumulates_and_records_on_error():
    t: dict = {}
    with pipeline._timed(t, "a"):
        time.sleep(0.02)
    with pipeline._timed(t, "a"):
        time.sleep(0.02)
    with pytest.raises(ValueError):
        with pipeline._timed(t, "b"):
            raise ValueError
    assert t["a"] >= 0.03 and "b" in t     # hai lần ngủ 0,02s (đồng hồ Windows thô, làm tròn 2 chữ số)


def test_score_counts_extra_places():
    truth = [{"name": "Yabai-Ten Ramen", "address": "1119 Hoàng Sa"}]
    got = [{"name": "Yabai-Ten Ramen", "address": "1119 Hoàng Sa"}, {"name": "Quán ma", "address": None}]
    assert score_case(truth, got)["extra"] == 1
