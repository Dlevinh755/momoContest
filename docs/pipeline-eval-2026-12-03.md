# Đánh giá pipeline trích xuất trên 7 video TikTok thật (2026-12-03)

Cấu hình: `LLM_MODEL=z-ai/glm-5.3-flash`, `ASR_MODEL=openai/whisper-large-v3-turbo`, `RESOLVER=none`, `VIDEO_HEIGHT=720`, chạy đúng như production (có dừng sớm), máy dev Windows.
Bộ case: [`bench/cases.jsonl`](../bench/cases.jsonl) (7 link, mô tả của chủ dự án + đáp án đã kiểm tra bằng khung hình). Chạy lại: `python -m uv run python -m bench.probe [--ids 1,2] [--force-all-tiers]`. Kết quả thô từng case: [`docs/eval/2026-12-03/`](eval/2026-12-03/).

Cách lấy đáp án: tải từng video, xem bảng khung hình mỗi 3 giây + 7 giây cuối, và nghe lại âm thanh bằng Whisper trên chính file video. Đáp án nằm trong trường `truth` của `bench/cases.jsonl`. Lưu ý: #6 chỉ có MỘT quán (mô tả ban đầu ghi "nhiều quán"); #3 chưa có đáp án vì không đọc được nội dung.

## Kết quả từng case

| # | Loại | Dừng ở | Chi phí | Thời gian | Tên | Địa chỉ | Đánh giá |
|---|---|---|---|---|---|---|---|
| 1 | Buffet, giá vé, địa chỉ cuối | tầng 3 | $0,00199 | 38s | ✅ Hàn Quốc Quán | ✅ 300-302 Nguyễn Gia Trí, Bình Thạnh | **Đạt phần lõi**, thiếu chi tiết giá (xem F7) |
| 2 | Review có voice, địa chỉ trên hình cuối | tầng 2 (conf 0,6, `needs_review`) | $0,00052 | 20s | ⚠️ "Hankook" (đúng: **Hancook**) | ❌ trống | **Trượt** |
| 3 | Bài ảnh TikTok `/photo/` | không chạy được | $0 | 29s | – | – | **Trượt**: `Unsupported URL` (F5) |
| 4 | Chỉ chữ + nhạc Nhật | tầng 3 | $0,00132 | 26s | ✅ Robata AN | ✅ 15C Lê Thánh Tôn + giờ 10h30-23h30 | **Đạt hoàn toàn** |
| 5 | Nhiều quán, voice, địa chỉ cuối mỗi đoạn | tầng 3 (`needs_review`) | $0,00219 | 63s | ⚠️ 2/4 quán có tên | ⚠️ 2/4 đúng | **Trượt một phần** (F1, F6) |
| 6 | Một quán, voice, địa chỉ đầu video | tầng 2 (conf 0,6, `needs_review`) | $0,00064 | 13s | ⚠️ "Dabai Ten Ramen" (đúng: **Yabai-Ten**) | ⚠️ chỉ "đường Hoàng Sa" (đúng: 1119 Hoàng Sa, P. Nhiêu Lộc) | **Trượt một phần** |
| 7 | Chỉ hình + chữ, địa chỉ cuối | tầng 2 (conf 0,6, `needs_review`) | $0,00050 | 7s | ✅ Fukatsu | ❌ trống (có 2 chi nhánh) | **Trượt một phần** |

Tổng hợp trên 9 quán thực sự có trong 6 video chạy được (#1, 2, 4, 5×4, 6, 7):
- Đúng tên chính xác: **5/9**; đúng tên nếu chấp nhận sai chính tả (Hankook, Dabai): **7/9** (mục tiêu ≥ 90%).
- Đúng địa chỉ đầy đủ (số nhà + đường): **4/9** (mục tiêu ≥ 80%); thêm 1 quán đúng tên đường nhưng thiếu số nhà.
- Chi phí trung bình **$0,00119/video** (mục tiêu ≤ $0,001): video dừng ở tầng 2 ≈ $0,0005-0,0006, video lên tầng 3 ≈ $0,0013-0,0022.
- Thời gian trung bình **27,7s** (7s đến 63s), chưa tính lần thử lại do lỗi 403.
- Cả hai video lên tầng 3 mà ra được địa chỉ (#1, #4) đều đúng; cả ba video dừng ở tầng 2 (#2, #6, #7) đều **mất địa chỉ**. Đây là mẫu hình rõ nhất của lần chạy này.

## Phát hiện (xếp theo mức độ ảnh hưởng)

### F1. Luồng audio-only của TikTok có thể không chứa lời nói → Whisper "bịa" (nghiêm trọng, đã chứng minh nguyên nhân)
- #5: transcript của pipeline chỉ là câu bịa "Hãy subscribe cho kênh Ghiền Mì Gõ…" lặp lại. Cùng video, nếu tách âm thanh từ **file video đầy đủ** thì Whisper nghe ra đủ 4 quán ("bún riêu cay mận… tiệm hủ tiếu người Hoa… quán cơm tấm… mì Ý").
- Đã loại trừ nguyên nhân tăng tốc 1,15x: luồng audio-only (`media.mp3`, tải bằng `AUDIO_FORMAT`) cho ra transcript bịa ở cả 1,0x lẫn 1,15x; âm thanh lấy từ file video cho kết quả đúng ở 1,15x. Vậy `media.mp3` của TikTok trong video này chỉ là nhạc nền, còn giọng đọc nằm ở nhánh khác.
- Với #1, #2, #6 (giọng là âm thanh gốc) thì không bị. Nên lỗi **ngẫu nhiên theo video và im lặng**: không có cảnh báo nào, tầng 2 coi như "không có lời".
- Đề xuất: với TikTok, lấy âm thanh từ bản gộp (video 3-20 MB, đã tải trong tầng 3 vẫn phải tải); hoặc phát hiện transcript bịa (cụm "Hãy subscribe…" lặp, quá ngắn so với độ dài video) rồi tải bản gộp và chạy lại ASR.

### F2. Quy tắc dừng ở tầng 2 quá dễ: tên quán + conf ≥ 0,6 là dừng, không cần địa chỉ (nghiêm trọng)
- `pipeline.run_tiers`: `is_done(out.extraction, tier2_accept_confidence, ..., False)` chỉ xét tên và độ tin cậy. #2, #6, #7 đều dừng ở đây với địa chỉ trống, trong khi địa chỉ nằm trên hình ở cuối video (đúng nơi tầng 3 đọc được, xem #1, #4).
- Cái giá: đưa #2/#6/#7 lên tầng 3 thêm ≈ $0,0008-0,0014 mỗi video, kéo chi phí trung bình lên khoảng $0,0017-0,002/video, gấp đôi mục tiêu. Cần chọn: (a) chấp nhận vượt mục tiêu, (b) tầng 3 rẻ hơn khi chỉ cần địa chỉ (chỉ gửi khung đầu + đuôi, vài ảnh thay vì cả video), (c) chỉ vào tầng 3 khi thiếu địa chỉ/conf thấp (đang là 0,6 nên luôn dừng).
- Ngay cả khi dừng, `needs_review` đã được bật, tức người dùng thấy cảnh báo "chưa chắc chắn", nhưng chưa có đường tự động bù địa chỉ.

### F3. Tên quán sai chính tả vì lấy từ Whisper khi biển hiệu có chữ rõ (cao)
- #2: "Hankook" thay vì "HANCOOK" (chữ lớn trên hình, xuất hiện nhiều giây). #6: "Dabai Ten Ramen" thay vì "Yabai-Ten Ramen" (chữ cách điệu trên hình). Tầng 2 không có hình nên chọn cách Whisper nghe được; conf chỉ 0,6, `needs_review` bật.
- Hệ quả nối tiếp: tên sai → tìm sai trên bản đồ / không tra được quán. Sửa F2 cũng sửa luôn F3 cho các video này.

### F4. Whisper bịa cụm "Hãy subscribe cho kênh …" ở đoạn không có tiếng (trung bình)
- Xuất hiện trong 5/6 transcript (trừ #6): #4 chỉ có đúng câu đó, #5 chỉ toàn câu đó, các video có voice (#1, #2) thì thêm vào cuối, #7 nằm sau vài câu lời bài hát. Prompt đã dặn model bỏ qua nhưng vẫn tốn token, có lúc làm model tưởng "có lời".
- Đề xuất: lọc các cụm bịa đã biết (và bất kỳ đoạn lặp ≥ 2 lần) trước khi đưa vào LLM; coi transcript chỉ gồm cụm bịa là "không có lời nói" (tầng 2 không thêm giá trị → có thể bỏ qua ASR ngay).

### F5. Bài ảnh TikTok (`/photo/`) không được hỗ trợ (cao với nhóm video này)
- yt-dlp: `Unsupported URL`; ứng dụng hiển thị thông báo chung "Không tải được video này… riêng tư/đã xoá/bị chặn", sai nguyên nhân và gợi ý bấm "Thử lại" vô ích.
- Đã thử: lấy HTML trang bằng `curl_cffi` giả Chrome (trả 200 nhưng không có dữ liệu bài đăng, chỉ khung app) và thử đổi `/photo/` thành `/video/` (403, chưa kết luận vì 403 chập chờn, xem F6). Cần nghiên cứu thêm (API công khai của TikTok, oEmbed lấy caption, hoặc dịch vụ ngoài) trước khi hứa hỗ trợ.
- Việc nhỏ nên làm ngay: nhận diện `/photo/` và trả thông báo riêng ("TikTok bài ảnh chưa được hỗ trợ"), kèm gợi ý nhập tay; không để dùng lượt/chờ vô ích.
- Khi hỗ trợ được, pipeline sẽ khác: không có âm thanh để nghe, chỉ có caption + chữ trên ảnh (vision trên ảnh, không cần `shrink_video`).

### F6. Video nhiều quán: bỏ sót tên rõ ràng và tách một quán thành nhiều mảnh (cao)
Truth #5 có 4 quán; pipeline trả 5 mục:
- Bún riêu (350 Hoà Hảo): tên null, địa chỉ cụt "Hoà Hảo, F.8" (mất số 350). Tên cách điệu khó đọc, nhưng Whisper bản đầy đủ có nói "bún riêu cay mận" (F1).
- Khải Ký Mì Gia (119 Vĩnh Viễn) ✅, Sợi & Sốt - Mì Ý - Hoà Hảo (494/28 Hoà Hảo) ✅.
- Cơm Tấm Nga (746 Sư Vạn Hạnh, 7:00-22:00): chữ **đọc rõ trong khung 480px** mà pipeline trả hai mục vụn: một mục "cơm sườn nướng, cá nướng" không tên/địa chỉ, một mục địa chỉ "Hạnh, Q.10", món "mì xíu mại", giờ "đến 22:00" (cũng không tên). Tức đã thấy khung nhưng đọc cắt dở và ghép sai.
- Nguyên nhân khả dĩ: video 76s bị giới hạn `MAX_FRAMES=40` → khung cách nhau ~2s (`even.mp4`, 39 khung), mỗi địa chỉ chỉ hiện vài giây nên chỉ lọt 1-2 khung, có thể là khung đang chuyển cảnh; thêm vào đó model không có transcript để đối chiếu. Chưa xác minh khung nào bị mất (cần xem `even.mp4`).
- `may_have_more_places=true` + `needs_review` đúng, nhưng chưa có cơ chế hợp nhất mục vụn (cùng quán).

### F7. Schema không chứa giá theo hạng vé / khuyến mãi / nhiều chi nhánh; một số trường bị dùng sai (trung bình)
- #1 (đúng yêu cầu của bạn): có vé 169k (T2-T6 11h-16h), 187k (trưa T7-CN, đi 4 tính 3), giảm 10% HSSV với vé 249k. Pipeline chỉ có `price_range: "169k-187k"` và nhét lịch của vé vào `opening_hours` ("T2-T6 11h-16h (giá vé 169k)…") thay vì giờ mở cửa; **mất hoàn toàn vé 249k và ưu đãi HSSV**.
- #7: có 2 chi nhánh (D5 Thạnh Mỹ Tây và 407/4 Sư Vạn Hạnh), tên món + giá trên hình (155xu, 75xu); kết quả chỉ có `dishes: ["sushi"]`, không địa chỉ nào, `district: Quận 10` suy từ caption (đúng với CN2, sai với CN1).
- #2: giá trên hình 45-85k, pipeline trả "30k-50k" theo lời nói mơ hồ.
- `address` bị lẫn chú thích của model: #6 `"đường Hoàng Sa (theo transcript, có thể sai)"`; nên đưa vào `confidence`/cờ, không nhét vào chuỗi dữ liệu.
- Đề xuất: thêm trường `price_notes` (chuỗi ngắn về hạng vé/ưu đãi) và `branches` (hoặc cho phép nhiều Place cùng tên khác địa chỉ), tách `opening_hours` khỏi lịch giá.

### F8. Tải TikTok chập chờn lỗi 403 (trung bình, có thể chỉ do máy dev)
- Lần chạy đầu: #1 và #5 hết 3 lần thử vẫn 403, #4 và #6 phải thử lại mới được; chạy lại vài phút sau cả hai thành công. Tức ~1/3 lần tải đầu tiên là 403.
- Khoảng chờ giữa các lần thử chỉ 2s, 4s (`_with_retry`). Người dùng thấy "Không tải được video này" dù chỉ cần đợi.
- Đề xuất: thử lại lâu hơn (vài chục giây, có jitter) cho riêng lỗi 403 của TikTok, và nút "Thử lại" ở UI cần giữ nguyên (đã có). Chưa rõ trên Railway có bị tương tự không: cần đo lại sau khi triển khai.

## Điểm tốt đã thấy
- Khi lên được tầng 3, đọc chữ trên hình khá chắc: #1 và #4 đúng tên, địa chỉ, giờ mở cửa, conf 0,9-0,95.
- #5: hai quán lấy đủ địa chỉ có số nhà + giờ mở cửa đúng 100% (Khải Ký, Sợi & Sốt).
- Cơ chế `needs_review` hoạt động đúng chỗ: mọi kết quả sai/thiếu (#2, #5, #6, #7) đều được gắn cờ; không có kết quả sai nào được báo conf cao.
- Chi phí tầng 2 rất rẻ ($0,0005-0,0006, 7-20s).

## Hạn chế của đánh giá này
- Chỉ 7 video (6 chạy được), một lần chạy cho mỗi video (không lặp để đo độ dao động của model). Chưa chạy `--force-all-tiers` để so sánh tầng 3 với video dừng ở tầng 2.
- Đáp án do tôi đọc từ khung hình và đối chiếu mô tả của bạn; #5 tên quán đầu (bún riêu) là chữ cách điệu, tôi không đọc chắc được.
- `RESOLVER=none` nên không đo được khâu tra địa điểm (toạ độ, `place_id`).
- Lỗi 403 và độ trễ đo trên máy dev Windows, chưa đại diện cho server.

## Việc nên làm (đề xuất, chưa làm gì trong code)
1. **F1**: lấy âm thanh từ bản gộp cho TikTok / phát hiện transcript bịa rồi chạy lại.
2. **F2**: không dừng ở tầng 2 khi thiếu địa chỉ; kèm tầng 3 rẻ hơn (khung đầu + đuôi) để giữ chi phí.
3. **F5**: thông báo riêng cho `/photo/`; nghiên cứu cách đọc bài ảnh.
4. **F4/F7**: lọc cụm Whisper bịa, thêm trường giá/khuyến mãi/chi nhánh, bỏ chú thích khỏi `address`.
5. **F6**: tăng khung cho video dài nhiều quán (hoặc cắt đoạn theo "đoạn có chữ nổi"), hợp nhất mục vụn cùng quán.
6. Chạy lại bộ này sau mỗi thay đổi (`bench.probe`), ghi bảng kết quả mới vào file đánh giá có ngày.


---

# Cập nhật sau khi sửa F1, F2 và prompt (cùng ngày)

Thay đổi: (F1) TikTok lấy âm thanh từ bản gộp hình + tiếng và lọc câu Whisper bịa; (F2) không dừng ở tầng 1/2 khi quán chưa có địa chỉ (`REQUIRE_ADDRESS`, mặc định bật), tầng 3 xong vẫn thiếu địa chỉ thì `needs_review`; (prompt) liệt kê từng món kèm giá dạng "Tên món - giá", cấm từ chung chung ("giá rẻ", "giá học sinh sinh viên", "siêu ngon", "ngon rẻ chất lượng"...), ưu tiên tên trên biển hiệu hơn tên nghe từ Whisper, địa chỉ không kèm chú thích; `clean_dishes` bỏ điểm chấm "8.5/10" model ghi nhầm vào chỗ giá. Kết quả thô: [`docs/eval/2026-12-03-after-fix/`](eval/2026-12-03-after-fix/).

## Kết quả sau khi sửa

| # | Dừng ở | Chi phí | Thời gian | Kết quả so với đáp án |
|---|---|---|---|---|
| 1 | tầng 3 | $0,00173 | 132s* | ✅ tên, địa chỉ; giờ vé T2-T6; có đủ 3 mức vé 169k / 187k (đi 4 tính 3) / 249k và "HSSV giảm 10% cho vé 249k" (trước đây mất vé 249k và ưu đãi) |
| 2 | tầng 3 | $0,00155 | 61s | ✅ **Hancook** (trước: Hankook), 263 Nguyễn Tri Phương, 9h-22h, món + giá đọc từ hình (Mì Jajang Bò Băm 50k, Thịt Heo Sốt Chua Ngọt 85k...). Lần chạy thứ hai đọc phường "Điện Hồng" thay vì "Diên Hồng" |
| 3 | không chạy được | $0 | 14s | ❌ vẫn `Unsupported URL` (F5 chưa làm) |
| 4 | tầng 3 | $0,00053 | 25s | ✅ như trước |
| 5 | tầng 3, `needs_review` | $0,00282 | 45s | ⚠️ **đủ 4 quán có tên** (trước 2/4) nhờ nghe được giọng; Cơm Tấm Nga + Khải Ký đúng tên/địa chỉ/giờ. Hai quán Hoà Hảo đọc sai địa chỉ ("Hồ Hảo Hớn" thay "Hoà Hảo", "454/28" thay "494/28", ở cả hai lần chạy) |
| 6 | tầng 3 | $0,00209 | 41s | ✅ **Yabai-Ten Ramen** (trước: Dabai), "1119 Hoàng Sa" (thiếu "P. Nhiêu Lộc"), giá 50k-120k |
| 7 | tầng 3 | $0,00116 | 74s | ✅ Fukatsu, **cả 2 chi nhánh**, giờ 11:00-13:30 / 17:00-21:30, món + giá từ hình (Super Nigiri 155k, Udon 75k) |

\* #1 chạy lại sau lỗi 403 nên số giây có thể gồm cả thời gian thử lại.

| Chỉ số (9 quán, 6 video chạy được) | Trước | Sau | Mục tiêu |
|---|---|---|---|
| Đúng tên quán (chính xác, tính cả tên #6, #2) | 5/9 | **9/9** (tên bún riêu ở #5 viết chưa chắc: "Cay Mẫn"/"Cây Mần") | ≥ 90% |
| Đúng địa chỉ (số nhà + đường) | 4/9 | **7/9** | ≥ 80% |
| Chi phí TB / video | $0,00119 | **$0,00165** (+38%) | ≤ $0,001 |
| Thời gian TB | 27,7s | **~63s** | – |
| Video dừng ở tầng 2 mất địa chỉ | 3/6 | 0/6 | – |

- **F1 xác nhận:** #5 giờ có transcript thật (4 quán) thay cho câu bịa; #1/#2/#6 không bị ảnh hưởng.
- **F2 xác nhận:** cả 6 video đều lên tầng 3 và có địa chỉ, đúng thứ tôi dự đoán là đổi lại bằng chi phí.
- **Lưu ý về phần chữ trên hình:** kết quả đọc địa chỉ trên chữ nhỏ/cách điệu dao động giữa các lần chạy (A2 trong `known-issues.md`). #5 hai lần liền đều đọc sai "Hoà Hảo", trong khi lần đầu của đợt thử trước lại đọc đúng. Chỉ chạy 1-2 lần mỗi video nên chưa đo được độ dao động.

## Món + giá và từ chung chung
- Món đã được liệt kê dạng "Tên món - giá" ở #1, #2, #7; #5 và #6 chủ yếu lấy từ lời nói nên món ít giá hơn (voice không đọc giá).
- #1: "Buffet lẩu nướng Hàn Quốc ~100 món (có thịt bò) - 169k", "Buffet trưa T7-CN đi 4 tính 3 - 187k", "Buffet vé 249k (HSSV giảm 10%)": không còn cụm "giá học sinh sinh viên" suông.
- #6: lần chạy đầu model ghi điểm chấm vào chỗ giá ("Mì ramen miso cay - 8.5/10") dù prompt đã cấm; thêm bước `clean_dishes` trong code (có test), chưa chạy lại video này.
- Một cụm chung chung còn lọt: #2 lần chạy đầu có "bình dân" trong review; sau đó đã thêm "bình dân" vào danh sách cấm (lần chạy sau không còn). Prompt chỉ giảm chứ không đảm bảo tuyệt đối; muốn chắc cần lọc từ khoá trong code.
- Vài món có thể sai/thừa so với video: #2 có "Ba Chỉ Heo Nướng Tương Đỏ - 130k", "Cơm ... - 58k" mà tôi chưa kiểm chứng với khung hình (tôi chỉ xem bảng mỗi 3 giây).
- #1/#4/#7 được chạy trước hai chỉnh sửa prompt cuối (điểm chấm, "bình dân"), #2/#5/#6 sau.

## Cái giá phải trả và việc còn lại
- **Chi phí và độ trễ tăng**: mọi video thiếu địa chỉ ở tầng 1/2 đều lên tầng 3. Trung bình $0,00165/video (vượt mục tiêu 65%), thời gian ~63s. Nếu muốn lùi: `REQUIRE_ADDRESS=false` trong `.env` (trả lại hành vi cũ, mất địa chỉ ở các video chỉ có địa chỉ trên hình). Hướng giữ cả hai: tầng 3 "địa chỉ" rẻ hơn (chỉ khung đầu và đuôi dạng ảnh) thay cho cả video.
- Chưa làm: F3 (tên sai chính tả: đã đổi một phần nhờ có hình ở tầng 3), F5 (bài ảnh `/photo/`), F6 (hợp nhất mục vụn, khung cho video dài), F7 phần schema (giá theo vé hiện nằm trong `dishes`/`review`), F8 (lỗi 403).
- Đo độ dao động của việc đọc chữ trên hình (chạy mỗi video 3-5 lần) trước khi kết luận về chất lượng tầng 3.


---

# Giai đoạn tối ưu: gộp tầng, đọc địa chỉ hai lần, tải nhẹ hơn (cùng ngày)

Thay đổi (mỗi cái có công tắc trong `.env`): `MERGE_TIER2` (bỏ lời gọi chữ tầng 2, Whisper chạy song song với thu nhỏ video, một lời gọi duy nhất), `VERIFY_ADDRESS` (đọc lại địa chỉ từ ảnh 1024px, không cho model thấy lần đọc đầu), TikTok tải bản 720p nhẹ hơn (`MUXED_FORMAT`), `timings` từng bước, `pipeline_version` + `app.cli reextract`. Bộ test thêm #8, #9 (bạn gửi). Kết quả thô: `docs/eval/2026-12-03-final/`.

## Kết quả cuối (8 video, 1 lần chạy mỗi video, cấu hình mặc định mới)
| Chỉ số | Cơ sở sau F1/F2 | Cấu hình mới | Cổng |
|---|---|---|---|
| Đúng tên | 9/9 | **10/11 (91%)** | ≥ 90% |
| Đúng địa chỉ | 7/9 (78%) | **9/11 (82%)** | ≥ 80% |
| Chi phí TB / lớn nhất | $0,00165 / $0,0028 | **$0,00119 / $0,00247** | ≤ $0,003 |
| Thời gian trung vị / p95 | ~53s / 132s | **18,9s / 35s** | p95 ≤ 60s |

Thời gian TB từng bước (s): tải 4,5 · Whisper 2,8 · shrink 3,3 · LLM tầng 3 6,5 · đọc lại địa chỉ 6,4 · tổng 19,6.

Tên "sai" duy nhất (#8) là sạp bà cụ không có tên riêng: model đặt "Sạp hủ tiếu xào của bà cụ U90", đáp án không có tên chuẩn để so. Địa chỉ sai duy nhất là hai quán Hoà Hảo ở #5 (vẫn đọc "Hồ Hảo Hớn", A2 trong `known-issues.md`); lần đọc thứ hai đánh dấu `needs_review` cho các quán không khớp.

## Đọc kết quả thế nào cho đúng
- **Một lần chạy mỗi video, tám video.** Độ dao động giữa các lần (đọc chữ trên hình, tốc độ model, TikTok 403) lớn: cùng cấu hình có lần thời gian TB 42-58s (các lần trước, lúc máy đang chạy pytest song song và TikTok chậm) và lần này 19,6s. Đừng coi 19,6s là con số cố định; so sánh công bằng cần chạy lặp.
- Các phần cải thiện thời gian đến từ ba nguồn không tách riêng được trong lần đo này: bỏ lời gọi tầng 2 (~4-5s), ASR chạy chồng shrink (~3-5s), và tải bản 720p (tải 12-15s xuống ~4,5s). Bản 720p không làm tụt độ chính xác trên bộ này.
- Hai lần chạy giữa chừng (merge-only, merge + verify, 1080p) cho kết quả thấp hơn cả về tên (#5 có lần chỉ 2/4) lẫn thời gian, nên chưa chứng minh được tính năng đọc lại địa chỉ cải thiện độ chính xác một mình; số đo chỉ cho thấy cấu hình tổng thể đạt các cổng đề ra.

## Bỏ hướng gom batch (ghi lại lý do)
Batch API của OpenRouter giảm 50% giá token nhưng hiện chỉ cho văn bản và bất đồng bộ (trung vị ~7 phút), không dùng được cho lời gọi video chiếm ~63% chi phí. Gộp nhiều video vào một lời gọi chỉ bớt ~8% (phần prompt hệ thống) và làm model trộn thông tin giữa các video. Chi phí tầng 3 tỉ lệ với số khung hình (~270 token mỗi khung), nên đòn bẩy thật là giảm khung thừa, chưa làm. Xem lại nếu OpenRouter hỗ trợ batch cho video.

## Chưa làm (hoãn)
Chia video dài theo đoạn (Q10), thử model khác, bỏ ASR khi chỉ có nhạc, bỏ khung gần giống, kết quả sớm trên giao diện, nút chạy lại cho admin trên web.


## Chia video dài theo đoạn (Q10): làm xong, để TẮT mặc định (`CHUNK_LONG_VIDEOS=false`)
Video > 45s chia đoạn 30s gối 4s, mỗi đoạn có khung + Whisper + lời gọi riêng (song song, tối đa 20 khung mỗi đoạn), rồi gộp trùng (`extraction/segments.py`). Thử trên hai video dài (#5 76s, #6 88s), kết quả thô ở `docs/eval/2026-12-03-chunked/`:

| | Không chia đoạn (cấu hình mặc định) | Chia đoạn |
|---|---|---|
| Đúng tên | 5/5 | 5/5 |
| Đúng địa chỉ | **3/5** | **5/5** (#5 đủ 4/4) |
| Quán thừa (không có trong đáp án) | **0** | **2** (#5 một mục "Quán mì Ý (tên không rõ)", #6 một mục "Yatai Ten") |
| Chi phí TB / lớn nhất | $0,00115 / $0,00144 | $0,00253 / $0,00301 (gấp ~2,2 lần) |
| Thời gian TB | 30s | 33s |

Kết luận: chia đoạn đọc được địa chỉ của video nhiều quán tốt hơn, nhưng đoạn lẻ đôi khi bịa thêm quán (người dùng không muốn thư viện có quán giả; chúng được lưu thẳng vào thư viện) và chi phí gấp đôi, chạm trần $0,003. Mới thử 2 video, một lần mỗi video, nên chưa đủ để bật mặc định; công tắc có sẵn. Hướng cải thiện: loại mục chỉ có `confidence < 0.6`, không có địa chỉ và không trùng quán nào ở đoạn kề; hoặc chỉ chia đoạn khi tầng 1 báo `may_have_more_places`. `bench/score.py` giờ đếm thêm "quán thừa" vì thước đo cũ chỉ đo recall (quán đáp án tìm được) mà không phạt quán bịa.
