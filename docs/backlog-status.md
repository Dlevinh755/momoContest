# Trạng thái backlog so với code

Đối chiếu backlog sản phẩm (22 mục CAP/RET/SOC/TRU/OPS/DEF) với code ngày 2026-12-03, và quyết định đã chốt. Thuật ngữ: backlog dùng "Spot", giao diện và code dùng "quán". Chi tiết thiết kế nằm ở `INTENT.md`; chi tiết cài đặt ở `CLAUDE.md`.

Ký hiệu: ✅ đã có / đã làm xong · 🔨 đang làm hoặc đã lên kế hoạch · ⛔ cắt hoặc hoãn có chủ đích.

| Mã | Tên | Trạng thái | Ghi chú / quyết định |
|---|---|---|---|
| CAP-01 | Tiếp nhận link video | ✅ | Dán link (kể cả cả đoạn chia sẻ), nút dán clipboard, chặn link ngoài TikTok/YouTube/Facebook/Google Maps (client + server), PWA nhận "Chia sẻ" trên Android, **link Google Maps của một quán** (đầy đủ hoặc rút gọn; dùng chung đường "quán không có video" với CAP-05). Không nhập toàn bộ Saved của TikTok, không nhận link danh sách đã lưu của Maps. iOS chỉ có clipboard. |
| CAP-02 | Trạng thái xử lý và phục hồi | ✅ | Lý do lỗi dễ hiểu (`error_message`), trạng thái một phần/cần kiểm tra lại, nút Thử lại không tạo video trùng, báo và làm nổi quán khi xong. Job lỗi cũ được giữ để thống kê tỷ lệ thành công. |
| CAP-03 | Nhận diện đúng quán và chi nhánh | ✅ | Top-3 ứng viên, nhãn "Chưa xác nhận", chọn chi nhánh / sửa tay / xác nhận, theo từng người; đi kèm khi chia sẻ. Không tự hỏi lại khi nhiều chi nhánh (đã bỏ). |
| CAP-04 | Bộ kiểm thử chất lượng trích xuất | 🔨 P5 | `bench/` đã có khung nhưng `testset.jsonl` còn trống. Cần ~25 URL thật + tên quán kỳ vọng từ chủ dự án. Ngưỡng 90% tên / 80% quận / ≤ 0,001 USD mỗi video chỉ là **mục tiêu đo**, không phải cổng phát hành. |
| CAP-05 | Thêm Spot thủ công | ✅ | Tab "Tại chỗ": GPS hoặc địa chỉ gõ tay, tên và ghi chú để trống được (tên tạm "Quán chưa đặt tên", nguồn "Bạn tự thêm"); tra địa chỉ/toạ độ bằng OSM (Nominatim), lỗi mạng vẫn lưu được; không có UI ghim vị trí khi thêm (xem quán trên bản đồ ở RET-04), không gợi ý khi gõ. Từ chối quyền vị trí thì chuyển sang nhập địa chỉ. Quán chỉ có toạ độ thì riêng tư; có địa chỉ thì chia sẻ được (người nhận nhận bản sao). Sửa tên/địa chỉ/ghi chú sau được. |
| RET-01 | Chất lượng tìm kiếm tiếng Việt | ✅ một phần · 🔨 | Tìm bằng câu hỏi tự nhiên + lý do từng kết quả đã có; badge hiện đúng điều kiện đã nới (P1). Còn thiếu bộ truy vấn tiếng Việt thật có kết quả kỳ vọng (P5). |
| RET-02 | Bộ lọc thư viện | 🔨 P5 | Hiện chỉ lọc theo loại quán. Thêm quận và giá, nhưng chỉ bật cho trường đủ độ phủ (≥ 70%) đo bằng lệnh CLI trên dữ liệu thật. |
| RET-03 | Trạng thái Muốn thử / Đã đi | 🔨 P5 | Cột trạng thái trên `user_places`; không tự gắn sao khi chọn "Đã đi". |
| RET-04 | Bản đồ Spot đã lưu | ✅ | Leaflet + OSM, nút "Bản đồ" ở danh sách quán; chạm ghim mở thẻ quán, đóng bản đồ để quay lại danh sách; chỉ thư viện của chính người dùng. Ghim chính xác khác ghim ước lượng (OSM tra từ địa chỉ); quán chưa có vị trí chỉ được đếm. Độ phủ phụ thuộc resolver và OSM, xem `docs/known-issues.md`. |
| SOC-01 | Tạo danh sách Spot | ✅ | List riêng tư/bạn bè/link, không trùng quán trong cùng list, trạng thái rỗng. Chưa chặn trùng tên list. |
| SOC-02 | Mời người đồng hành, quản lý thành viên | ✅ bằng cách khác | Đáp ứng bằng nhóm chat (mời theo username, link `/g/`, chủ nhóm xoá thành viên) và chia sẻ list qua link. Guest chỉ **xem**; muốn tương tác phải đăng nhập (không làm bỏ phiếu ẩn danh). **Cần sửa backlog:** cột tiêu chí nghiệm thu của dòng này đang bị thay bằng đoạn chat ý tưởng, nên khôi phục 5 tiêu chí cũ hoặc viết lại theo mô hình này, và chuyển đoạn chat sang cột "Cơ sở/nguồn". |
| SOC-03 | Cùng đóng góp Spot vào list | ⛔ → thay thế | Không làm list đồng sở hữu. Thay bằng **danh sách quán của nhóm chat** (✅ P4): ghi ai gửi và lúc nào, mọi thành viên gỡ được. |
| SOC-04 | Chia sẻ shortlist | ✅ | List/quán chia sẻ bằng link (có xem trước Open Graph), thu hồi bằng đổi hoặc tắt link. |
| SOC-05 | Phản hồi thích/không thích từng Spot | ⛔ | Giả thuyết chưa kiểm chứng; sao và bình chọn đã phủ phần lớn nhu cầu. |
| SOC-06 | Bình chọn và chốt quán | ✅ | Trong nhóm chat: 2–10 quán, đổi phiếu được, hoà thì bình chọn lại, hạn giờ. |
| SOC-07 | MealMeal AI trong list chung | ✅ bằng cách khác | `@MealMeal` trong chat lọc trong các quán của nhóm (chưa có điều kiện "bắt buộc" so với "ưu tiên mềm", chưa hỏi thêm tiêu chí). |
| TRU-01 | Minh bạch nguồn và giới hạn cam kết | ✅ | Logo nền tảng + link nguồn mở lại, nhãn AI trích xuất / bạn nhập / bạn đã xác nhận, nhãn "Bạn tự thêm" / "Từ Google Maps" cho quán không có video, "Nội dung trong video", dòng giải thích không xác minh, không dùng nhãn "đã xác thực". |
| TRU-02 | Tín hiệu quảng bá/tài trợ | ⛔ | Chưa có dữ liệu đánh giá; tránh biến tín hiệu xác suất thành kết luận. |
| OPS-01 | Quyền truy cập danh sách dùng chung | ✅ | Riêng tư mặc định, kiểm quyền ở server, thu hồi link, có test thu hồi. Vì không có list đồng sở hữu nên không có quyền sửa theo thành viên. |
| OPS-02 | Đo lường phễu Capture → Retrieval | ✅ một phần · 🔨 P5 | Event đã đủ (`video_submitted` có nền tảng, `extraction_finished`, `result_viewed`, `maps_opened`…). Còn thiếu dashboard phễu trong màn Quản trị. |
| OPS-03 | Theo dõi chất lượng AI và chi phí | ✅ | Chi phí theo nền tảng/tier, tỷ lệ thành công, độ trễ, ghi cả cuộc gọi lỗi, cảnh báo trước trần ngân sách (banner + email admin mỗi ngày). |
| DEF-01 | Thu thập tiêu chí đi ăn | ⛔ | Giả thuyết, cần nghiên cứu người dùng trước. |

## Việc còn lại trong backlog (không phải code)
- Sửa dòng SOC-02 (xem ghi chú ở trên) và CAP-01 (thêm tiêu chí cho link Google Maps, phụ thuộc CAP-05).
- Cập nhật cột "Loại công việc / trạng thái" theo bảng này.
- Cung cấp ~25 URL thật và tên quán kỳ vọng cho CAP-04.
