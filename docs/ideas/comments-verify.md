# Ý tưởng: Lấy thêm top 5 bình luận để xác thực review

> **Trạng thái:** chưa triển khai, để sau khi có điều kiện (xem "Điều kiện để làm").
> **Ghi lại:** 2026-12-03 theo yêu cầu của chủ dự án.

## Ý tưởng
Với mỗi video / quán, lấy thêm khoảng **5 bình luận nổi bật nhất** để làm bằng chứng phụ cho phần review mà AI trích xuất: bình luận hay có người xác nhận tên quán, địa chỉ, giá ("quán ở số 12 Lê Lai nha", "ăn rồi, ngon thật"), hoặc phản bác ("quán này đóng cửa rồi"). Dùng để tăng độ tin cậy hoặc để hạ độ tin cậy (liên quan `docs/known-issues.md` A2 và A7), không để hiển thị lại nguyên văn cho người dùng.

## Phạm vi: tất cả các nguồn (chủ dự án chốt 2026-12-03)
Mục tiêu là làm cho **cả bốn nguồn**: bình luận video YouTube, TikTok, Facebook và đánh giá Google Maps. Hiện mới có đường rõ ràng cho YouTube; ba nguồn còn lại chưa có cách hợp lệ đã kiểm chứng, nên để sau và cần nghiên cứu từng nguồn trước khi làm.

| Nguồn | Cách lấy | Tình trạng |
|---|---|---|
| **Bình luận video YouTube** | yt-dlp: `getcomments: True`, `extractor_args={"youtube": {"comment_sort": ["top"], "max_comments": ["50,50,0,0,1"]}}`; sau đó sắp lại theo `like_count` và cắt 5–10. Đã kiểm tra trong yt-dlp 2026.11.23. | Dùng được. Railway đang bị YouTube chặn (`docs/youtube-blocked.md`). |
| **Bình luận video TikTok** | yt-dlp chỉ trả `comment_count`, **không** lấy nội dung (đã kiểm tra trong extractor). API chính thức của TikTok (Research / Display) theo hiểu biết của mình không cho đọc bình luận video tuỳ ý; chưa kiểm chứng. | Chưa có cách hợp lệ. Cần nghiên cứu: API chính thức nếu có, hoặc dịch vụ bên thứ ba (nằm trong vùng xám về điều khoản). |
| **Bình luận video Facebook** | yt-dlp chỉ trả `comment_count`, **không** lấy nội dung. Graph API theo hiểu biết của mình chỉ cho đọc bình luận của Page mình quản lý hoặc cần quyền được duyệt; chưa kiểm chứng. | Chưa có cách hợp lệ. Như trên. |
| **Đánh giá của Google Maps** | Places API (New), trường `reviews`: tối đa 5 đánh giá mỗi quán, không chọn được theo số sao. | API Google bị chặn ở Việt Nam (`known-issues.md` A1), hiện không dùng được. Cào trang Maps hoặc dịch vụ cào thuê **không** nên dùng: trái điều khoản, hay vỡ, nằm ngoài thiết kế hiện tại (`places/maps_link.py` cố ý không tải nội dung trang). |

Cách làm đề xuất khi triển khai: mỗi nguồn là một bộ điều hợp riêng trả về cùng một dạng `{text, likes_or_stars, source}` (giống mẫu `Resolver`), để thiếu nguồn nào thì pipeline vẫn chạy với nguồn còn lại.

Lưu ý nghĩa "nhiều sao": bình luận YouTube xếp theo **lượt thích** (`like_count`); đánh giá Google Maps có **số sao** nhưng API không cho chọn "nhiều sao nhất". Khi làm cần chốt dùng tiêu chí nào cho từng nguồn.

## Rủi ro và nguyên tắc khi làm
- **Bình luận là nội dung của người lạ**, coi là dữ liệu không đáng tin: đưa vào model tách khỏi phần chỉ dẫn (như `assistant/chat_bot.py` làm với tin chat) để chặn prompt injection.
- Tốn thêm request và làm chậm bước metadata; chỉ bật ở tầng nào có lợi và đo bằng bộ video test (CAP-04) trước và sau.
- Thêm token vào prompt nên ảnh hưởng chi phí (mục tiêu ≤ 0,001 USD mỗi video).
- Bình luận thuộc về người viết và nền tảng: dùng làm tín hiệu nội bộ, không phát tán lại nguyên văn trong app.

## Điều kiện để làm
1. Server chạy lại và YouTube không còn bị chặn (hoặc đã có proxy / home-fetcher) cho phần YouTube.
2. Có bộ video test ~25 URL thật để đo xem bình luận có thật sự tăng độ chính xác.
3. Với TikTok, Facebook và Google Maps: nghiên cứu và kiểm chứng một nguồn hợp lệ cho từng nền tảng (API chính thức, hoặc nhà cung cấp thay thế đã xem kỹ điều khoản và chi phí). Chưa có thì nguồn đó bỏ qua, không làm cào trái phép.
