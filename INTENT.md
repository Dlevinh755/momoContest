# INTENT — MealMeal

## Vấn đề
Người dùng lướt TikTok, YouTube hay Facebook thấy video review quán ăn hay thì lưu lại. Lâu dần số video lưu nhiều đến mức không thể tìm lại đúng quán lúc cần chọn chỗ ăn.

## Mục tiêu
Từ một link video, tự trích xuất thông tin quán ăn có cấu trúc và lưu lại. Giai đoạn sau sẽ dùng dữ liệu này cho chatbot tìm quán, ví dụ hỏi "quán ốc nào ở Q.4 dưới 100k?".

## Người dùng
Người Việt hay lưu video ẩm thực trên mạng xã hội.

## Điểm khác biệt
Đã có nhiều app tương tự ở nước ngoài (GeoTok, TokSpot, NextBite…). MealMeal tập trung vào thị trường Việt Nam: video nói tiếng Việt, Facebook Reels, địa chỉ kiểu VN và chatbot tiếng Việt.

## Phạm vi bước 1 (MVP trích xuất)
- **Đầu vào:** link TikTok, YouTube/Shorts hoặc Facebook Reels.
- **Giao diện:** API FastAPI (Python): `POST /extract {url}` trả JSON.
- **Kiến trúc 3 tầng:** pipeline chạy từ nguồn rẻ đến nguồn đắt. Mỗi tầng **cộng thêm** nguồn vào ngữ cảnh chứ không thay thế nguồn trước. Sau mỗi tầng, model `z-ai/glm-5.3-flash` trích xuất lại JSON từ toàn bộ ngữ cảnh đang có, rồi từng quán được chuẩn hoá bằng **Google Places API** (Text Search) để lấy `place_id`.
  - **Tầng 1 — Metadata:** `yt-dlp` lấy tiêu đề, mô tả, hashtag và tag vị trí, chưa tải video. Có cookie và curl-cffi cho TikTok và Facebook. GLM xử lý phần text.
  - **Tầng 2 — + Lời nói:** tải video, `ffmpeg` tách audio (mono 16 kHz), gửi `openai/whisper-large-v3-turbo` lấy transcript, rồi GLM xử lý metadata + transcript.
  - **Tầng 3 — + Hình ảnh:** video hạ xuống khoảng 480p, lấy mẫu 1 khung hình/giây và bỏ khung trùng, rồi GLM xử lý metadata + transcript + video (đọc chữ trên màn hình, biển hiệu, món ăn).
- **Điều kiện dừng sớm:** dừng ngay sau tầng hiện tại khi **mọi quán** đều có tên, `confidence ≥ 0.8` và khớp được `place_id` với `match ≥ 0.75`. Nếu chưa đạt thì lên tầng tiếp theo. Hết tầng 3 thì lưu kết quả tốt nhất và đánh dấu `needs_review`.
  - `match` là điểm khớp giữa quán trích ra và kết quả Places. Điểm này gộp độ giống tên (đã bỏ dấu, so mờ) với mức trùng địa chỉ hoặc quận. Trọng số sẽ tinh chỉnh trên bộ test.
  - Để video nhiều quán không dừng quá sớm khi mới thấy 1 quán, model trả thêm cờ `may_have_more_places` (ví dụ caption ghi "top 5"). Khi cờ này bật thì không dừng.
- **Lưu trữ:** **SQLite** gồm các bảng videos, places, video_places, kèm transcript, metadata thô, tầng đã dừng và chi phí từng lần gọi.
- **Schema:** một video ứng với **nhiều quán**. Mỗi quán có: tên, địa chỉ, quận/thành phố, món nổi bật, khoảng giá, giờ mở cửa, nhận xét, mốc thời gian trong video, nguồn bằng chứng (lời nói / chữ trên màn hình / caption) và độ tin cậy.
- **Mọi model AI đều gọi qua OpenRouter** (một API key, một hoá đơn), không chạy model nào trên máy. Ngoài OpenRouter chỉ có yt-dlp, ffmpeg và Google Places API.
- **Chọn model (mặc định):** GLM-5.3-Flash cho hình và chữ (khoảng 0,036 / 0,08 USD trên 1 triệu token) + Whisper-large-v3-turbo cho lời nói (khoảng 0,0002 USD mỗi phút audio). Tổng chi phí dưới 0,001 USD cho mỗi video 60 giây. GLM-5.3-Flash **không nhận audio**, nên phải có Whisper đi kèm.
- **Benchmark trên bộ test để xác nhận:**
  - Phần lời nói: so turbo với `openai/whisper-large-v3` (khoảng 0,00045 USD/phút) và `openai/gpt-4o-mini-transcribe`.
  - Cả pipeline: so pipeline 3 tầng với baseline một lần gọi `google/gemini-2.5-flash-lite` (nhận được cả video lẫn audio).
  - Thống kê tỉ lệ video dừng ở từng tầng. Kiểm tra xem dừng sớm có làm giảm độ chính xác so với chạy đủ 3 tầng không.

## Nguyên tắc: rẻ nhưng hiệu quả
- Luôn chọn model rẻ nhất đạt tiêu chí thành công trên bộ test. Chỉ nâng cấp model ở bước nào benchmark cho thấy đang yếu, ví dụ đổi turbo sang large-v3 nếu nhận tiếng Việt kém.
- Cache theo ID video: một link đã xử lý thì không xử lý lại.
- Google Places: chỉ gọi khi model đã trích ra tên quán, và cache kết quả theo tên + quận để không gọi lại ở tầng sau. Dùng gói trường dữ liệu tối thiểu (ID, toạ độ, địa chỉ) để nằm trong hạn mức miễn phí hàng tháng.
- Khi xử lý hàng loạt video cũ thì dùng bản `:batch` của OpenRouter (rẻ hơn khoảng 35–50%).
- Ghi lại chi phí từng lần gọi vào SQLite để theo dõi chi phí trung bình mỗi video.

## Ngoài phạm vi (giai đoạn sau)
Chatbot, tìm kiếm ngữ nghĩa (Postgres + pgvector), app di động hoặc share sheet, Instagram, nhiều người dùng và đăng nhập.

## Tiêu chí thành công
Có bộ test **30 video** tự gán nhãn, đa dạng: có lời / chỉ nhạc nền, chữ trên màn hình, video nhiều quán, đủ 3 nền tảng. Đạt **≥90% đúng tên quán** và **≥80% đúng địa chỉ** (khớp `place_id`). Chi phí model trung bình **≤ 0,001 USD mỗi video** (chưa tính Google Places). Có báo cáo so sánh chi phí và độ chính xác giữa các model.

## Rủi ro
- Tải TikTok/Facebook dễ hỏng do nền tảng đổi cấu trúc trang, chặn theo vùng hoặc đòi cookie. Cần cập nhật yt-dlp thường xuyên và luôn lưu link gốc.
- Whisper (nhất là bản turbo) hay "bịa" chữ khi chỉ có nhạc nền, ví dụ câu "Hãy subscribe cho kênh…". Prompt cho GLM phải coi transcript là nguồn có thể sai, và chỉ tin thông tin khớp với hình hoặc metadata. Turbo cũng có thể kém large-v3 với tiếng Việt và giọng địa phương.
- GLM-5.3-Flash được quảng bá cho coding và agent, chưa rõ đọc chữ tiếng Việt trên màn hình tốt đến đâu. Bộ test phải có video mà thông tin chỉ nằm trên chữ màn hình.
- Bảng xếp hạng OpenRouter đo lượng dùng, không đo chất lượng. Phải chọn model dựa trên benchmark riêng.
- Chỉ lưu metadata và kết quả trích xuất, không phát tán lại video gốc.
