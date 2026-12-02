"""Nhật ký hành vi người dùng (user_events) và các bộ đếm hạn mức đọc từ đó.

Thêm loại event mới vào CLIENT_EVENTS (nếu client được gửi) thay vì thêm bảng mới.
Hình dạng event `video_submitted` ({"cached": bool, "platform": ...}) là hợp đồng với `new_videos_today`.
Event đo phễu Capture → Retrieval: `video_submitted` → `extraction_finished` (pipeline, mỗi người giữ video) →
`details_opened` / `result_viewed` (client; result_viewed = mở một kết quả tìm kiếm) → `maps_opened` / `source_opened`.
"""
import json

from . import db
from .budget import day_start_utc

# Event client được phép gửi lên qua POST /me/events (event phía server ghi trực tiếp)
CLIENT_EVENTS = {"result_viewed", "maps_opened", "place_copied", "transcript_opened", "source_opened", "details_opened"}


def log_event(user_id: int, type_: str, job_id: str | None = None, data: dict | None = None) -> None:
    with db._lock, db.connect() as conn:
        conn.execute(
            "INSERT INTO user_events(user_id,type,job_id,data,created_at) VALUES(?,?,?,?,?)",
            (user_id, type_, job_id, json.dumps(data, ensure_ascii=False) if data else None, db.now()),
        )


def searches_today(user_id: int) -> int:
    with db.connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM user_events WHERE user_id=? AND type='search' AND created_at >= ?",
                            (user_id, day_start_utc())).fetchone()[0]


def new_videos_today(user_id: int) -> int:
    """Số video MỚI (không tính video đã có sẵn kết quả) user gửi từ 0h hôm nay."""
    with db.connect() as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM user_events WHERE user_id=? AND type='video_submitted' "
            "AND created_at >= ? AND json_extract(data, '$.cached') = 0",
            (user_id, day_start_utc())).fetchone()[0]


def delete_user_events(user_id: int) -> None:
    with db._lock, db.connect() as conn:
        conn.execute("DELETE FROM user_events WHERE user_id=?", (user_id,))


def export_events(user_id: int) -> list[dict]:
    with db.connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT type, job_id, data, created_at FROM user_events WHERE user_id=? ORDER BY id", (user_id,))]


def count_today(user_id: int, type_: str) -> int:
    """Số event loại này user đã tạo từ 0h hôm nay (dùng cho hạn mức nhẹ như lời mời kết bạn)."""
    with db.connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM user_events WHERE user_id=? AND type=? AND created_at >= ?",
                            (user_id, type_, day_start_utc())).fetchone()[0]
