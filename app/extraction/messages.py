"""Thông báo dễ hiểu cho người dùng từ trạng thái / lỗi của job (không lộ lỗi thô của yt-dlp hay model)."""

_LIVE = "Video đang phát trực tiếp, hãy thử lại khi đã phát xong."
_BLOCKED = ("Không tải được video này. Có thể video ở chế độ riêng tư, đã bị xoá, hoặc nền tảng đang chặn "
            "tải tạm thời. Bạn thử lại sau nhé.")
_DNS = ("Máy chủ MealMeal đang không kết nối được tới nền tảng của video (lỗi mạng hoặc DNS), không phải do video. "
        "Bạn thử lại sau ít phút nhé.")
_DNS_MARKERS = ("resolving timed out", "could not resolve host", "name resolution", "getaddrinfo failed",
                "name or service not known")
_RESTART ="Máy chủ vừa khởi động lại khi đang xử lý video này. Bấm Thử lại."
_GENERIC = "Có lỗi khi xử lý video này. Bấm Thử lại, nếu vẫn lỗi hãy thử lại sau."
_PARTIAL = "Chỉ xử lý được một phần video, kết quả có thể thiếu quán."
_REVIEW = "MealMeal chưa chắc chắn về kết quả của video này, bạn nên kiểm tra lại."


def friendly_error(status: str, error: str | None, needs_review: bool = False) -> str | None:
    """Câu thông báo cho người dùng, hoặc None khi mọi thứ bình thường."""
    if status == "download_failed":
        e = (error or "").lower()
        if "trực tiếp" in e:
            return _LIVE
        if any(m in e for m in _DNS_MARKERS):
            return _DNS
        return _BLOCKED
    if status == "error":
        return _RESTART if (error or "") == "server restarted" else _GENERIC
    if status == "partial":
        return _PARTIAL
    if status == "done" and needs_review:
        return _REVIEW
    return None
