# MealMeal: giới thiệu tính năng (dùng làm nội dung slide)

> Mỗi mục `##` có thể làm thành 1 slide. Gạch đầu dòng là ý chính để đưa lên slide, phần "Nói thêm" là gợi ý lời thuyết trình.

---

## 1. Vấn đề

- Ai cũng lướt TikTok, YouTube, Facebook và lưu rất nhiều video review quán ăn.
- Lưu nhiều đến mức **không tìm lại được** đúng quán khi cần chọn chỗ ăn.
- Đi ăn cùng bạn bè, mỗi người giữ một đống video riêng, khó cùng chọn một quán.

**Nói thêm:** Video lưu xong là "chôn" luôn. Thông tin quán (tên, địa chỉ, giá) nằm lẫn trong lời nói và hình ảnh của video.

## 2. MealMeal là gì

- Ứng dụng web **biến video review thành danh sách quán ăn có cấu trúc**.
- Dán một link video, app tự đọc ra: tên quán, địa chỉ, món nổi bật, khoảng giá, giờ mở cửa, nhận xét.
- Tìm lại bằng câu hỏi tự nhiên, ví dụ: "quán ốc nào ở Q.4 dưới 100k?".
- Làm riêng cho **thị trường Việt Nam**: video tiếng Việt, Facebook Reels, địa chỉ kiểu Việt, giao diện tiếng Việt.

## 3. Cách dùng trong 3 bước

1. **Dán link** video TikTok / YouTube / Facebook vào ô trên cùng (dán cả đoạn chia sẻ cũng được, app tự tách link; có nút dán từ clipboard). Trên Android, cài MealMeal vào màn hình chính rồi bấm **Chia sẻ** trong TikTok/YouTube để lưu thẳng.
2. **Chờ vài giây**: màn hình hiện tiến trình (đọc link → nghe lời nói → xem hình ảnh → phân tích).
3. **Quán xuất hiện** trong thư viện của bạn, kèm ảnh, giá, món, loại quán.

## 4. Tính năng chính (đã có)

### 4.1 Trích xuất quán từ video
- Hỗ trợ **TikTok, YouTube/Shorts, Facebook Reels**.
- Một video có thể chứa **nhiều quán**, app tách riêng từng quán.
- Với mỗi quán: tên, địa chỉ, quận, món nổi bật, giá, giờ mở cửa, nhận xét, loại quán, phong cách (ví dụ #sânvườn).
- Video cũ, video đã có người khác lưu: **dùng lại kết quả, không xử lý lại** (nhanh và tiết kiệm).
- Video lỗi hiện **lý do dễ hiểu** (đang phát trực tiếp, bị chặn tải, riêng tư…) và có nút **Thử lại**; xong thì báo và làm nổi quán mới. Link ngoài ba nền tảng bị từ chối ngay kèm lời nhắn.

### 4.2 Hỏi MealMeal (tìm bằng câu hỏi tự nhiên)
- Gõ như nói chuyện: "cafe sân vườn giá rẻ", "món Nhật có máy lạnh".
- AI hiểu điều kiện (loại quán, khu vực, giá) và phần mô tả mơ hồ (không khí, phong cách).
- Kết quả kèm **lý do ngắn** vì sao quán phù hợp.
- Ít kết quả thì gợi ý thêm các quán "gần giống" và nói rõ đã nới điều kiện nào.

### 4.3 Thư viện quán gọn gàng
- Mỗi quán là **một thẻ**, kể cả khi quán xuất hiện trong nhiều video (tự gộp quán trùng).
- Lọc theo loại quán (cafe, trà sữa, quán ăn, lẩu nướng, bar…).
- Dải "Mới lưu", nút mở Google Maps, xem lại video gốc (thẻ có logo TikTok/YouTube/Facebook nhỏ cho biết nguồn).
- **Minh bạch nguồn:** tên, địa chỉ, món, mô tả là do AI trích xuất từ video; sao và nhận xét là của riêng bạn; phần review ghi rõ là "Nội dung trong video". MealMeal không xác minh chất lượng quán hay độ thật của review.
- **Xác nhận chi nhánh:** quán AI chưa chắc hiện nhãn "Chưa xác nhận"; bấm để chọn đúng chi nhánh trong 3 gợi ý, sửa tay hoặc giữ nguyên. Lựa chọn chỉ áp dụng cho thư viện của bạn và đi kèm khi bạn chia sẻ quán.

### 4.4 Chấm sao cho quán đã lưu
- Chấm **1–5 sao** kèm nhận xét ngắn (tuỳ chọn), sửa hoặc xoá được.
- Chỉ chấm được quán **mình đã lưu**.
- Bỏ lưu quán thì ẩn sao, lưu lại thì sao quay về.

### 4.4a Bản đồ quán đã lưu
- Nút **Bản đồ** ở danh sách quán mở bản đồ OpenStreetMap với các quán của riêng bạn. Chạm ghim để xem tên, địa chỉ, mở Google Maps hoặc quay lại thẻ quán.
- **Ghim đặc** là vị trí chính xác; **ghim viền đứt** là vị trí ước lượng từ địa chỉ và có thể lệch. Quán chưa có vị trí không bị vẽ bừa, chỉ được đếm; bấm "Tìm vị trí" để tra thêm.

### 4.4b Lưu quán không cần video
- **Tại chỗ:** thấy quán ngon ngoài đời (quán lề đường, không có link)? Bấm "Lưu vị trí hiện tại" hoặc gõ địa chỉ; tên và ghi chú để trống được, bổ sung sau. Địa chỉ và toạ độ được tra bằng OpenStreetMap.
- **Link Google Maps:** dán link một quán trên Google Maps (đầy đủ hoặc rút gọn) vào ô lưu là có quán, không tốn chi phí AI.
- Quán loại này ghi rõ nguồn "Bạn tự thêm" / "Từ Google Maps", tìm được bằng ô hỏi như quán khác. Chỉ có vị trí mà chưa có địa chỉ thì chỉ mình bạn thấy.

### 4.5 Bạn bè, list, chat và chọn quán cùng nhau
- **Bạn bè:** kết bạn bằng username hoặc link mời; chặn và báo cáo; chọn mức hiển thị quán: riêng tư / bạn bè / ai có link. Sao và nhận xét của bạn bè hiện trên thẻ quán.
- **List:** tạo list ("Ốc Q.4", "Date night"), chia sẻ cho bạn bè hoặc bằng link xem không cần đăng nhập; thu hồi bằng cách đổi hoặc tắt link.
- **Chat 1-1 và chat nhóm** (tối đa 30 người): gửi thẻ quán cho nhau, thời gian thực.
- **Danh sách quán của nhóm:** các quán đã gửi vào nhóm gom thành một danh sách kèm người gửi và giờ gửi; ai trong nhóm cũng gỡ bớt được.
- **MealMeal AI trong chat:** gọi `@MealMeal` để lọc và gợi ý trong các quán của nhóm, có thể soạn sẵn bản nháp bình chọn (người dùng phải bấm xác nhận).
- **Bình chọn:** cả nhóm bỏ phiếu, đổi phiếu được, hoà thì bình chọn lại giữa các quán hoà.
- **Khám phá:** quán bạn bè đang chia sẻ, lọc theo khu vực, mỗi gợi ý ghi rõ lý do.

### 4.6 Tài khoản và đăng ký
- Đăng ký bằng **email + username + mật khẩu**, xác minh qua email.
- Đăng nhập bằng username hoặc email; có **quên và đặt lại mật khẩu**.
- **Tải toàn bộ dữ liệu của mình** (file JSON) và **xoá tài khoản** cùng dữ liệu bất kỳ lúc nào.
- Có Điều khoản sử dụng và Chính sách quyền riêng tư.

### 4.7 Trang quản trị (cho admin)
- Xem **chi phí API** hôm nay, theo ngày, theo loại, theo nền tảng, tỷ lệ video thành công/thất bại và độ trễ, so với trần chi phí ngày; có **cảnh báo trước khi chạm trần**.
- **Bật/tắt đăng ký** tài khoản mới bằng một nút gạt (tránh bị đăng ký ồ ạt khi đang phát triển).
- Tạo tài khoản (kể cả admin khác), khoá/mở khoá tài khoản.

## 5. AI hoạt động thế nào (slide kỹ thuật, đơn giản hoá)

- Pipeline **3 tầng, từ rẻ đến đắt**; dừng ngay khi đã đủ chắc chắn:
  1. **Chữ**: tiêu đề, mô tả, hashtag của video.
  2. **+ Lời nói**: chuyển giọng nói thành chữ.
  3. **+ Hình ảnh**: chỉ lấy các khung hình đổi cảnh, đọc biển hiệu, chữ trên màn hình, món ăn.
- Mỗi tầng **cộng thêm** thông tin chứ không làm lại từ đầu.
- Phần lớn video xong ở tầng 1–2, nên chi phí rất thấp (mục tiêu dưới **0,001 USD/video**).
- Tất cả model AI gọi qua một cổng duy nhất (OpenRouter), mỗi lần gọi đều được ghi lại chi phí.

## 6. Kiểm soát chi phí và chống lạm dụng

- **Trần chi phí mỗi ngày** cho cả hệ thống; chạm trần thì tạm ngưng nhận video mới.
- **Hạn mức mỗi người dùng mỗi ngày** (số video mới, số lần tìm).
- Tài khoản mới: phải xác minh email mới dùng AI, và có hạn mức thấp hơn trong 7 ngày đầu.
- Giới hạn số lần đăng nhập/đăng ký theo IP.

## 7. Quyền riêng tư và an toàn

- Quán, list và sao có 3 mức hiển thị: riêng tư / bạn bè / ai có link (mặc định bạn bè). **Ghi chú riêng luôn riêng tư.** Người khác chỉ thấy thẻ công khai (không có ghi chú, bằng chứng, transcript).
- Mật khẩu chỉ lưu dạng băm (scrypt); phiên đăng nhập là mã ngẫu nhiên.
- Chỉ lưu **link và kết quả trích xuất**, không lưu hay phát lại video gốc.
- Người dùng tự tải về và tự xoá dữ liệu của mình.

## 8. Kiến trúc (cho người làm kỹ thuật)

- Một ứng dụng duy nhất (**modular monolith**): FastAPI (Python) + React, dữ liệu SQLite.
- Chia module: trích xuất, quán, tài khoản, bạn bè, list, chat, trợ lý AI, quản trị, lõi dùng chung.
- Thay đổi cấu trúc dữ liệu qua **migration đánh số** để nâng cấp không mất dữ liệu.
- Chưa dùng microservice vì chưa cần; có sẵn tiêu chí để xem xét lại khi lớn hơn.
- Triển khai bằng Docker lên Railway, có sao lưu dữ liệu.

## 9. Lộ trình sắp tới (chưa làm xong, nói rõ khi thuyết trình)

| Giai đoạn | Nội dung |
|---|---|
| Tìm lại tốt hơn | Trạng thái "Muốn thử / Đã đi"; lọc theo quận và giá (chỉ khi dữ liệu đủ tin cậy) |
| Đo lường | Dashboard phễu (lưu → trích xuất → mở quán → tìm → mở bản đồ); bộ kiểm thử 25 video thật và bộ câu hỏi tiếng Việt để đo chất lượng |

Chưa làm và có thể không làm: list đồng sở hữu, gợi ý tiêu chí đi ăn, nhận diện nội dung quảng bá/tài trợ, bình chọn cho khách chưa đăng nhập.

## 10. Điểm nổi bật để chốt slide

- **Tự động**: dán link là có quán, không phải gõ tay.
- **Rẻ**: AI chạy từ rẻ đến đắt, dừng sớm, dùng lại kết quả.
- **Dễ tìm lại**: hỏi bằng tiếng Việt tự nhiên.
- **Đúng với người Việt**: video tiếng Việt, địa chỉ Việt, Facebook Reels.
- **Có hướng phát triển**: từ công cụ cá nhân sang chọn quán cùng bạn bè.

## Gợi ý hình minh hoạ cho slide

- Slide 3: ảnh chụp màn hình ô dán link và màn hình tiến trình.
- Slide 4.2: ảnh chụp một câu hỏi và kết quả có lý do.
- Slide 4.4: thẻ quán có hàng 5 sao.
- Slide 4.7: màn Quản trị (chi phí API và nút bật/tắt đăng ký).
- Slide 5: sơ đồ 3 bậc thang (chữ → lời nói → hình ảnh) có mũi tên "dừng sớm".
