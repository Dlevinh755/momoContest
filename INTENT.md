# INTENT — MealMeal

## Vấn đề
Người dùng lướt TikTok, YouTube hay Facebook thấy video review quán ăn hay thì lưu lại. Lâu dần số video lưu nhiều đến mức không thể tìm lại đúng quán lúc cần chọn chỗ ăn. Và khi đi ăn cùng bạn bè, mỗi người giữ một đống video riêng nên rất khó cùng nhau chọn một quán.

## Mục tiêu
1. **Lõi (đã làm):** từ một link video, tự trích xuất thông tin quán ăn có cấu trúc và lưu vào thư viện cá nhân; hỏi lại bằng ngôn ngữ tự nhiên ("quán ốc nào ở Q.4 dưới 100k?").
2. **Lớp xã hội (đang làm):** người dùng chấm sao cho quán mình đã lưu, chia sẻ quán và list quán yêu thích cho bạn bè, nhận gợi ý từ quán của bạn bè, và cùng nhau chọn quán trong chat nhóm có MealMeal AI và bình chọn.

MealMeal vẫn là **công cụ lưu và tìm quán cá nhân, có thêm lớp chia sẻ và gợi ý**, chưa phải mạng xã hội ăn uống. Mọi tính năng xã hội phải làm cho công cụ cá nhân tốt hơn chứ không thay nó. Thị trường đầu tiên là **TP.HCM**, sau đó mở rộng cả nước.

## Người dùng
Người Việt hay lưu video ẩm thực trên mạng xã hội. **Đăng ký mở**: ai cũng tự tạo được tài khoản, nên các biện pháp chống lạm dụng chi phí AI và an toàn người dùng là điều kiện bắt buộc (xem "Tài khoản, an toàn và quyền riêng tư").

## Điểm khác biệt
Đã có nhiều app tương tự ở nước ngoài (GeoTok, TokSpot, NextBite…). MealMeal tập trung vào thị trường Việt Nam: video nói tiếng Việt, Facebook Reels, địa chỉ kiểu VN, chatbot và chat nhóm tiếng Việt.

---

## Nền đã có: trích xuất từ video (giai đoạn 1)
- **Đầu vào:** link TikTok, YouTube/Shorts hoặc Facebook Reels. **Giao diện:** API FastAPI (`POST /extract` → job → JSON).
- **Pipeline 3 tầng**, từ rẻ đến đắt; mỗi tầng **cộng thêm** nguồn vào ngữ cảnh rồi chạy lại LLM: metadata (yt-dlp) → + lời nói (Whisper) → + hình ảnh (video thu nhỏ, chỉ khung hình đổi cảnh). Dừng sớm khi mọi quán đều có tên, `confidence ≥ 0.8` và (nếu có resolver) khớp `place_id` với `match ≥ 0.75`; hết tầng 3 thì lưu kết quả tốt nhất và đánh dấu `needs_review`.
- **Một video ứng với nhiều quán.** Mỗi quán có: tên, địa chỉ, quận/thành phố, món nổi bật, khoảng giá, giờ mở cửa, nhận xét, mốc thời gian trong video, nguồn bằng chứng và độ tin cậy.
- **Mọi model AI gọi qua OpenRouter** (một key, một hoá đơn); chi phí từng lần gọi ghi vào bảng `calls`. Mặc định: GLM-5.3-Flash cho hình và chữ, Whisper-large-v3-turbo cho lời nói.
- **Nguyên tắc rẻ nhưng hiệu quả:** luôn chọn model rẻ nhất đạt tiêu chí trên bộ test; cache theo video (một video không bao giờ bị trả tiền hai lần, kể cả khi nhiều người dùng cùng lưu); resolver chỉ gọi khi đã có tên quán và cache theo truy vấn; xử lý hàng loạt dùng `:batch` của OpenRouter.
- **Chỉ lưu metadata và kết quả trích xuất**, không phát tán lại video gốc (người xem chỉ thấy link video nguồn).
- Chi tiết cài đặt hiện tại nằm ở `CLAUDE.md`; đề cương cũ của phần này giữ ở lịch sử git.

---

## Mô hình dữ liệu và nhận diện quán
Mọi tính năng xã hội cần "một quán là một thứ duy nhất": rating phải cộng được, list phải trỏ về cùng một quán, gợi ý không được lặp.

- **Quán dùng chung** có id riêng của MealMeal. Các cột `lat`, `lon` và `external_ids` (id Google/OSM nếu có) là tuỳ chọn. Toạ độ và `place_id` hiện nằm trong kết quả của resolver (mặc định Google Places) và trong dữ liệu quán thêm thủ công (xem dưới); `external_ids` vẫn chưa dùng. Dedupe vẫn chỉ dựa trên tên + địa chỉ, không dựa vào `place_id`.
- **Dedupe chỉ dựa trên tên + địa chỉ đã chuẩn hoá** (bỏ dấu, bỏ từ thừa như "quán", "nhà hàng", lấy quận từ địa chỉ; tái dùng `match_score` trong `app/places.py`). Quy tắc an toàn, vì gộp nhầm nghiêm trọng hơn tách đôi (rating của quán này đổ sang quán khác):
  1. Chỉ tự gộp khi cùng quận và tên rất giống.
  2. Địa chỉ thiếu số nhà hoặc tên quá chung ("Phở", "Cà phê") thì không tự gộp.
  3. Nghi ngờ thì để riêng.
  Bảng **alias** ghi lại mọi lần gộp để rating, list và `user_places` luôn theo sang quán đích.
- **`user_places`:** quán đã lưu của từng người, sinh ra từ các video họ lưu (tham chiếu video nguồn qua `user_videos`, vẫn giữ làm nguồn gốc) hoặc lưu từ quán người khác chia sẻ. Bỏ lưu là soft delete: rating bị ẩn và khôi phục khi lưu lại.
- **Quán chưa đủ thông tin:** thiếu tên thì không vào thư viện quán; thiếu địa chỉ hoặc `needs_review` thì lưu và **chấm sao riêng tư được** (rating là việc cá nhân, chặn lại sẽ khoá rating của gần như mọi quán khi chưa có resolver), nhưng chưa chia sẻ hay gửi vào chat được cho đến khi người dùng xác nhận (áp dụng từ bước 3).
- **Xác nhận và chọn chi nhánh (đã làm):** resolver giữ top-3 ứng viên chi nhánh. Quán chưa đạt ngưỡng tin cậy hiện nhãn "Chưa xác nhận"; người dùng chọn chi nhánh đúng, sửa tay tên/địa chỉ hoặc giữ nguyên kết quả của AI (nhãn "Bạn đã xác nhận"). Lựa chọn lưu **theo từng người** (`user_places.correction`), không đổi quán dùng chung hay thư viện của người khác. Khi chia sẻ, lựa chọn đi kèm để người nhận thấy đúng chi nhánh (nhãn "Bạn bè đã chọn chi nhánh"), trừ khi người nhận có video riêng của quán đó.
- **Quán không có video (P3):** người dùng thêm quán ngoài đời không có link bằng GPS hoặc địa chỉ gõ tay, hoặc dán link Google Maps của **một** quán (không nhận link danh sách đã lưu). Dữ liệu (tên có thể để trống, địa chỉ, toạ độ, ghi chú, nguồn "Bạn tự thêm" / "Từ Google Maps") nằm ở bảng riêng cho quán không có nguồn video, không giả làm dữ liệu AI trích xuất. Tra cứu địa chỉ dùng **OSM (Nominatim)**: miễn phí, chỉ tra khi người dùng bấm xác nhận (không gợi ý khi đang gõ, theo chính sách của Nominatim). Trích xuất video vẫn dùng Google vì độ khớp tên quán cao hơn. Quán chỉ có toạ độ mà chưa có địa chỉ thì riêng tư (chưa gửi vào chat/list được); có địa chỉ thì chia sẻ như quán khác và người nhận nhận một bản sao dữ liệu (không sao chép sao/ghi chú).
- **Thay đổi cấu trúc:** server chưa có dữ liệu thật, nhưng thiết kế sẽ đổi nên mọi thay đổi cấu trúc DB dùng **migration SQL đánh số** (`schema_migrations`, chạy một lần, chạy lại an toàn) để dữ liệu người dùng thật chuyển được khi thiết kế đổi.

## Tài khoản, an toàn và quyền riêng tư
**Tài khoản**
- Đăng ký mở. Google hoặc email là đường chính; username/password giữ cho tài khoản cũ. Tài khoản mới (dưới 7 ngày hoặc chưa xác minh) có hạn mức thấp hơn `USER_DAILY_VIDEOS`; mọi người vẫn chịu `DAILY_BUDGET_USD` toàn hệ thống.
- Bảng tài khoản thiết kế sẵn chỗ cho 2FA và nhiều nhà cung cấp đăng nhập để thêm sau mà không đổi cấu trúc.

**Bắt buộc trước khi mở đăng ký cho người ngoài** (theo Nghị định 13/2023/NĐ-CP về bảo vệ dữ liệu cá nhân):
- xác minh email, quên và đặt lại mật khẩu;
- tự xoá tài khoản kèm xoá dữ liệu cá nhân, và tải về dữ liệu của mình;
- chặn và báo cáo người dùng, giới hạn tốc độ gửi lời mời kết bạn;
- điều khoản sử dụng và chính sách quyền riêng tư hiển thị khi đăng ký (nêu rõ chat chữ có thể được gửi sang nhà cung cấp AI khi gọi MealMeal AI).

**Mức hiển thị** (cho quán, list, rating): `riêng tư` / `bạn bè` / `ai có link`.
- Mặc định **`bạn bè`**; có một cài đặt chung cho tài khoản và ghi đè được theo từng quán và từng list.
- `ai có link`: xem không cần đăng nhập qua link bí mật, nhưng không xuất hiện trong gợi ý hay tìm kiếm. Mức `công khai` (người lạ thấy và đóng góp vào gợi ý) **giữ chỗ trong thiết kế, chưa làm**.
- **Ghi chú riêng luôn riêng tư**, không có tuỳ chọn mở.

## Tính năng xã hội
- **Bạn bè:** hai chiều (gửi lời mời, đối phương chấp nhận). Tìm bằng **username** hoặc **link/mã mời cá nhân**; chưa có gợi ý "bạn có thể biết" hay đồng bộ danh bạ.
- **Rating:** sao 1–5 kèm nhận xét ngắn tuỳ chọn, sửa được, **chỉ cho quán đã lưu**. Người xem thấy rating của chính mình, của từng bạn bè (có tên), và điểm trung bình của bạn bè kèm số người. Chưa có điểm công khai hay bảng xếp hạng toàn app vì dễ bị thổi phồng bằng tài khoản giả.
- **List:** đối tượng mới có tên, mô tả và mức hiển thị riêng; một quán nằm được trong nhiều list. Người nhận xem được và lưu từng quán hoặc cả list về thư viện của mình. Chia sẻ qua bạn bè trong app hoặc link "ai có link" (kênh đưa người chưa có tài khoản vào app).
- **Khám phá (làm cuối):** tab lướt quán của **bạn bè** (người lạ để sau). Xếp hạng bằng luật đơn giản: rating bạn bè cao, mới lưu, đúng khu vực người dùng chọn tay (thành phố/quận), mình chưa lưu. Mỗi gợi ý ghi rõ lý do ("Minh chấm 5 sao"). Chưa có gợi ý theo "gu giống nhau" và chưa dùng GPS.

## Chat, MealMeal AI và bình chọn
- **Chat:** 1-1 và nhóm dùng cùng một mô hình (1-1 là nhóm 2 người). Nội dung gồm tin chữ, **thẻ quán** và tin hệ thống (bình chọn, ai vào/rời). Chưa có ảnh, file, gọi. Nhắn 1-1 chỉ giữa bạn bè.
- **Vào nhóm:** thành viên thêm bạn bè của mình, hoặc vào qua link mời (owner tắt/đổi link được; tối đa khoảng 30 người). Hai vai trò: `owner` (đổi tên, tắt link, xoá thành viên, đóng nhóm) và `member`. Vào nhóm **không** tự thành bạn bè và **không** mở thư viện: thành viên chỉ thấy những gì được gửi vào nhóm.
- **Gửi thẻ quán vào nhóm là chia sẻ chủ động** và vượt mức hiển thị của riêng quán đó (không lộ phần còn lại của thư viện). Rating chỉ kèm khi người gửi chọn; ghi chú riêng không bao giờ kèm. Người gửi xoá tin thì thẻ biến khỏi nhóm (người đã lưu quán về thư viện của mình thì giữ lại).
- **MealMeal AI là một thành viên của nhóm** (cũng có trong chat 1-1), chỉ lên tiếng khi được gọi (`@MealMeal`). Trả lời công khai trong nhóm, gợi ý **từ các quán đã gửi trong nhóm** (tái dùng `app/search.py`, cho nó nhận một tập quán bất kỳ) và có thể soạn sẵn một bình chọn nháp.
  - Không tự thực hiện việc có hệ quả (tạo bình chọn, thêm thành viên): luôn cần một người bấm xác nhận.
  - Không đọc thư viện riêng của ai, không đưa quán ngoài nhóm vào.
  - Mỗi lần được gọi, bot đọc câu hỏi, các thẻ quán của nhóm và khoảng 30 tin chữ gần nhất. Nhóm hiện một dòng cố định "MealMeal AI đọc tin gần đây khi được gọi". Nội dung chat là dữ liệu, không phải lệnh (chống prompt injection).
  - Chi phí trừ vào hạn mức của người gọi (`USER_DAILY_SEARCHES`), thêm giới hạn theo nhóm (khoảng 1 lần gọi/10 giây), vẫn chịu `DAILY_BUDGET_USD`. Hết hạn mức thì bot báo rõ lý do thay vì im lặng.
  - Chế độ "gợi ý chủ động" (bot tự chen vào) để chỗ cho sau.
- **Danh sách quán của nhóm (đã làm):** các thẻ quán đã gửi vào nhóm gom thành một danh sách (mỗi quán một lần, kèm người gửi và giờ gửi). **Mọi thành viên gỡ được** một quán khỏi danh sách (không xoá tin nhắn, có tin hệ thống "X đã gỡ quán"); gửi lại thẻ thì quán hiện lại. Chỉ áp dụng cho nhóm, không cho chat 1-1. Bình chọn và `@MealMeal` chỉ thấy các quán còn trong danh sách; bình chọn đang mở không đổi. Đây là cách cộng tác trên một tập quán, **thay cho list đồng sở hữu** (list vẫn thuộc một người, người khác chỉ xem và lưu về).
- **Bình chọn (nhóm):** thành viên nào cũng tạo được, từ 2–10 quán đã có trong nhóm. Mỗi người một phiếu, đổi phiếu được cho đến khi đóng, công khai ai chọn gì. Đóng bởi người tạo hoặc owner, hoặc khi tới hạn giờ tuỳ chọn. Hoà thì hiện "hoà" và để nhóm quyết (có thể tạo bình chọn lại giữa các quán hoà). Kết quả là tin hệ thống. Chưa bình chọn giờ giấc.
- **Thời gian thực:** SSE + `POST` (server đẩy tin xuống qua SSE, client gửi tin bằng `POST`). Sự kiện dùng một định dạng thống nhất để sau này đổi sang WebSocket chỉ đổi lớp truyền; client luôn có đường "lấy tin sau id N" để bù khi rớt kết nối. Chạy **một instance** (bộ phát tin trong tiến trình, nằm sau một giao diện để thay bằng Redis khi cần nhiều instance). Chưa có thông báo đẩy; chỉ có huy hiệu tin chưa đọc khi mở app.
- **An toàn tin nhắn:** chặn một người thì họ không nhắn 1-1 được và tin của họ trong nhóm chung bị ẩn với bạn; báo cáo tin gửi cho admin (và owner nhóm với tin trong nhóm) kèm vài tin xung quanh; xoá tin của mình được ("tin đã xoá"); lưu cho đến khi nhóm bị xoá; xoá tài khoản thì tin thành "Người dùng đã xoá tài khoản" còn nội dung chữ do người đó viết xoá theo yêu cầu.

---

## Kiến trúc và ranh giới module
**Quyết định: modular monolith, không microservice.** Một ứng dụng, một lần deploy, chia module có ranh giới rõ. Microservice giải quyết bài toán nhiều đội làm song song và scale từng phần độc lập, mà ta chưa có; đổi lại phải xử lý nhiều database (SQLite một file không làm được), gọi qua mạng, lỗi từng phần và vận hành nhiều thứ. Ranh giới module rõ trong một app giúp dễ sửa và mở rộng, và nếu sau này cần tách thì chỉ là việc cơ học.

| Module | Sở hữu |
|---|---|
| `extraction` | pipeline, fetch, prompts, jobs (phần hiện có) |
| `places` | quán dùng chung, alias, dedupe, `user_places`, rating |
| `accounts` | tài khoản, phiên, xác minh email, nhà cung cấp đăng nhập |
| `social` | bạn bè, chặn, mức hiển thị, list, link chia sẻ |
| `chat` | nhóm, tin nhắn, thành viên, bình chọn, bộ phát tin SSE |
| `assistant` | tìm kiếm và MealMeal AI |
| `core` | cấu hình, DB, migration, OpenRouter, ngân sách, hạn mức, nhật ký sự kiện, giới hạn tốc độ (không đặt tên `platform` vì trùng module chuẩn của Python) |

Quy tắc:
- Mỗi module có **hàm công khai** (service) và **bảng riêng**; module khác chỉ gọi hàm công khai, không `SELECT` thẳng vào bảng của module khác. Route API tách theo module (`APIRouter`).
- Giữ mẫu "cổng + bộ điều hợp" đang dùng (`Resolver`, OpenRouter) cho mọi thứ có thể thay: đăng nhập, bộ phát tin, lưu trữ, nhà cung cấp LLM.
- **SQLite (WAL)** cho đến khi có dấu hiệu thật (độ trễ ghi, vài trăm người dùng hoạt động mỗi ngày). Lớp dữ liệu mỗi module cô lập để chuyển Postgres chỉ sửa trong module đó. Không dùng ORM/Alembic; migration là các file SQL đánh số tự viết.
- Frontend tổ chức theo tính năng (library, friends, chat, assistant…) thay vì gom một chỗ.
- **Khi nào xem xét lại microservice:** tải trích xuất làm chậm API chat; cần đặt worker ở máy có IP khác (rủi ro YouTube chặn IP datacenter); cần nhiều instance. Ứng viên tách đầu tiên là **worker trích xuất** (nặng CPU và băng thông, vốn đã chạy dạng job nền).

## Thứ tự làm
0. ✅ **Tái cấu trúc, giữ nguyên hành vi:** tách `api.py` và `db.py` theo module, thêm migration đánh số; dùng bộ test hiện có làm lưới an toàn.
1. ✅ **Quán dùng chung + `user_places` + rating cá nhân** (rating là giá trị cá nhân, không cần bạn bè).
2. ✅ (một phần) **Tài khoản mở + an toàn.** Đã có: đăng ký email + username + mật khẩu (mặc định ĐÓNG, admin bật/tắt trong màn hình Quản trị), xác minh email (chưa xác minh thì không gọi AI), quên/đặt lại mật khẩu, tài khoản mới hạn mức thấp hơn, giới hạn đăng ký theo IP, tải dữ liệu cá nhân, tự xoá tài khoản, điều khoản và chính sách (bản nháp), màn hình Quản trị (chi phí API theo ngày/loại, quản lý tài khoản). **Còn thiếu trước khi mở đăng ký cho người ngoài:** (SMTP: chủ dự án báo đã thêm ngày 2026-12-03; nên thử gửi một email xác minh thật để chắc `APP_URL` và người gửi đúng), rà soát pháp lý hai trang điều khoản/chính sách và điền email liên hệ, đăng nhập Google (để sau). Chặn/báo cáo người dùng và giới hạn lời mời thuộc bước 3. Trong lúc đó chỉ admin tạo tài khoản như hiện nay.
3. ✅ **Bạn bè + mức riêng tư.** Đã có: kết bạn hai chiều (tìm đúng username hoặc link mời cá nhân đổi được), chặn, báo cáo người dùng (admin xem và đánh dấu xử lý), giới hạn 10 lời mời/ngày, mức hiển thị `riêng tư`/`bạn bè` (mặc định bạn bè, cài đặt chung + ghi đè từng quán, ghi chú riêng luôn riêng tư), sao và nhận xét của bạn bè hiện trên thẻ quán kèm điểm trung bình, và công tắc đăng ký 3 chế độ Đóng / Chỉ có link mời / Mở. Mức `ai có link` làm cùng bước 4 (khi có link chia sẻ list). Quán chưa có địa chỉ chưa hiện cho bạn bè.
4. ✅ **List + chia sẻ bằng link.** Đã có: list (tên, mô tả, riêng tư / bạn bè / ai có link, công tắc "kèm sao và nhận xét của tôi" mặc định tắt), một quán nằm được trong nhiều list, link xem công khai `/l/<mã>` (list) và `/p/<mã>` (một quán, mức hiển thị "ai có link") có thẻ xem trước Open Graph, đổi/tắt link thì link cũ chết, bạn bè xem list của nhau trong tờ Bạn bè, lưu một quán hoặc cả list về thư viện (quán lưu từ người khác mượn dữ liệu từ nguồn của người chia sẻ, không cần video riêng, không sao chép sao/nhận xét). Chia sẻ list là chia sẻ chủ động nên vượt mức hiển thị của từng quán; ghi chú riêng không bao giờ lộ.
5. ✅ **Chat 1-1 và nhóm** (thẻ quán) + SSE. Đã có: 1-1 giữa bạn bè và nhóm (tối đa 30 người, 20 nhóm mỗi người; thành viên nào cũng thêm được bạn của mình, link mời `/g/<mã>` do chủ nhóm bật/đổi/tắt, vào nhóm không thành bạn và không mở thư viện), tin chữ, thẻ quán (bản chụp lúc gửi, chỉ quán đã có địa chỉ, sao/nhận xét chỉ khi người gửi chọn, ghi chú riêng không bao giờ kèm, lưu được về thư viện), tin hệ thống, xoá tin (chủ nhóm xoá được tin người khác), chặn (tin người bị chặn bị ẩn, không đếm chưa đọc, không phát realtime), báo cáo tin kèm ngữ cảnh cho admin và chủ nhóm, chưa đọc, xoá tài khoản (tin thành "Người dùng đã xoá tài khoản", tuỳ chọn xoá luôn nội dung), thời gian thực SSE + POST với bù tin khi kết nối lại. Chạy MỘT instance cho đến khi thay bộ phát tin (`chat/realtime.py`).
6. ✅ **MealMeal AI trong chat:** gọi bằng `@MealMeal` (cả nhóm và 1-1), trả lời công khai bằng tin của bot (`kind='bot'`) qua realtime; chạy nền nên tin của người hỏi gửi đi ngay. Chỉ đọc các thẻ quán đã gửi trong cuộc trò chuyện và khoảng 30 tin chữ gần nhất (bỏ tin người mà người gọi đã chặn); tin nhắn là dữ liệu không đáng tin, nằm tách khỏi chỉ dẫn. Chi phí trừ vào `USER_DAILY_SEARCHES` của người gọi (chung bộ đếm với tìm kiếm), thêm giới hạn 1 lần/10 giây mỗi cuộc trò chuyện và `DAILY_BUDGET_USD`; hết hạn mức thì bot nói rõ lý do. Bot có thể soạn **bản nháp bình chọn** nhưng không tự tạo: một thành viên phải bấm "Tạo bình chọn này" (mỗi bản nháp dùng một lần). Chat hiện một dòng cố định rằng tin chữ được gửi tới nhà cung cấp AI.
7. ✅ **Bình chọn:** trong nhóm, từ 2–10 quán đã gửi vào nhóm (tối đa 5 bình chọn mở); mỗi thành viên một phiếu, đổi phiếu được đến khi đóng, danh sách người chọn công khai (phiếu của người đã rời nhóm không tính). Người tạo hoặc chủ nhóm đóng; có thể đặt hạn giờ tự đóng (1 phút – 7 ngày). Kết quả (thắng hoặc hoà) ghi vào nhóm bằng tin hệ thống; hoà thì bất kỳ thành viên nào cũng bình chọn lại giữa các quán hoà. Bình chọn hiện ngay trong khung chat và cập nhật theo thời gian thực.
8. ✅ **Khám phá:** quán bạn bè đang chia sẻ (theo đúng mức hiển thị của từng bạn, cần có địa chỉ), loại quán mình đã lưu và quán bạn bè chấm trung bình dưới 3 sao, lọc theo thành phố/quận nhập tay, xếp hạng đơn giản (sao bạn bè, độ mới, số bạn đã lưu); mỗi kết quả ghi lý do ("Minh chấm 5 sao"), kèm sao/nhận xét của bạn bè và nút lưu về thư viện. Chỉ trả thẻ công khai (không ghi chú riêng, bằng chứng, transcript); chưa gợi ý người lạ.

### Giai đoạn sau khi rà soát backlog (so với code, xem `docs/backlog-status.md`)
Backlog sản phẩm xếp social vào "R2", nhưng bước 3–8 ở trên đã xong; phần thiếu nằm ở lưu quán, độ chính xác, minh bạch, đo lường. Thứ tự đã chốt:
- **P1 ✅ Lưu quán và minh bạch:** lỗi video có lý do dễ hiểu và nút "Thử lại" (gửi lại không tạo video trùng); báo và làm nổi quán khi video xử lý xong; ô "Lưu quán mới" chặn link ngoài TikTok/YouTube/Facebook (cả phía server); nút dán từ clipboard; thẻ quán có logo nền tảng nhỏ, nhãn "Nội dung trong video" cho phần review và một dòng giải thích MealMeal không xác minh chất lượng quán hay độ thật của review; badge "đã nới điều kiện nào" khi tìm kiếm; PWA nhận "Chia sẻ" từ Android (manifest `share_target`, không làm app native; iOS chỉ có clipboard); event đo phễu `extraction_finished`, `result_viewed`.
- **P2 ✅ Xác nhận quán và chi nhánh** (xem "Mô hình dữ liệu").
- **P3 ✅ Quán không có video** (xem "Mô hình dữ liệu"): tab "Tại chỗ" (GPS hoặc địa chỉ, tên/ghi chú để trống được) và dán link Google Maps của một quán vào ô lưu; quán tìm được bằng ô hỏi như quán từ video.
- **P4 ✅ Danh sách quán của nhóm chat** (xem "Chat").
- **P5 Đo lường và tìm lại:** giám sát chi phí theo nền tảng/tier, tỷ lệ thành công, độ trễ, cảnh báo trước trần (✅ đã làm); dashboard phễu; bộ kiểm thử 25 video thật và bộ truy vấn tiếng Việt; trạng thái "Muốn thử / Đã đi"; bộ lọc theo quận, giá (chỉ bật cho trường đủ độ phủ dữ liệu).
- **P6 ✅ Bản đồ quán đã lưu:** Leaflet + OSM, chỉ thư viện của chính người dùng. Ghim đặc = vị trí chính xác (resolver, GPS, link Maps, chi nhánh đã chọn); ghim viền đứt = ước lượng tra từ địa chỉ bằng OSM, nói rõ có thể lệch; quán chưa có vị trí không bị vẽ như ghim mà được đếm riêng, kèm nút "Tìm vị trí cho N quán" (tra OSM theo nhóm nhỏ, kết quả ngoài Việt Nam bị bỏ).
- **Cắt/hoãn có chủ đích:** list đồng sở hữu và "AI trong list chung" (thay bằng danh sách quán của nhóm + `@MealMeal`); guest bỏ phiếu ẩn danh trên link chia sẻ (guest chỉ xem, tương tác thì đăng nhập); thu thập tiêu chí đi ăn (DEF-01), phản hồi thích/không thích từng quán (SOC-05), tín hiệu quảng bá/tài trợ (TRU-02) vì còn là giả thuyết chưa kiểm chứng. Ra mắt là mốc nội bộ, không có cổng cứng; ba ngưỡng trích xuất ở dưới chỉ là mục tiêu đo.

## Tiêu chí thành công
**Trích xuất (giữ nguyên):** bộ test 30 video tự gán nhãn, đa dạng (có lời / chỉ nhạc nền, chữ trên màn hình, nhiều quán, đủ 3 nền tảng). Đạt ≥ 90% đúng tên quán và ≥ 80% đúng địa chỉ; chi phí model trung bình ≤ 0,001 USD mỗi video (chưa tính resolver); có báo cáo so sánh chi phí và độ chính xác giữa các model.

**Dedupe quán:** trên video thật, tỉ lệ quán bị tách đôi (cùng quán, hai bản ghi) ≤ 5% và tỉ lệ gộp nhầm (hai quán khác nhau, một bản ghi) ≤ 1%; kiểm tra thủ công một mẫu 50 quán.

**Chi phí và vận hành:** chi phí AI trung bình mỗi người dùng mỗi tháng nằm trong hạn mức; tài khoản mới và các nhóm chat không làm cạn `DAILY_BUDGET_USD`.

**Xã hội:** theo dõi số người có ít nhất 1 người bạn, số quán đã được rating, số lần một người lưu quán từ chia sẻ/gợi ý của người khác, số nhóm chat hoạt động hàng tuần. **Ngưỡng đặt sau khi có người dùng thật**, không bịa trước.

## Ngoài phạm vi (để sau)
- Người lạ trong gợi ý và mức `công khai`; rating công khai và bảng xếp hạng toàn app.
- Gợi ý chủ động trong chat; gợi ý theo "gu giống nhau"; thông báo đẩy.
- Ghim vị trí trên bản đồ khi thêm quán thủ công; gợi ý địa chỉ khi gõ; link danh sách đã lưu của Google Maps; dùng OSM làm resolver chính cho trích xuất video. (GPS để lưu quán thủ công và bản đồ xem quán đã lưu **đã đưa vào phạm vi**: P3 và P6.)
- 2FA; chuyển Postgres; nhiều instance (Redis cho bộ phát tin).
- Ảnh/file/gọi trong chat; bình chọn giờ giấc; app di động native (PWA Android nhận "Chia sẻ" đã đưa vào phạm vi); Instagram.

## Rủi ro
- Tải TikTok/Facebook dễ hỏng do nền tảng đổi cấu trúc trang, chặn theo vùng hoặc đòi cookie; cloud IP thường bị YouTube chặn. Cần cập nhật yt-dlp thường xuyên và luôn lưu link gốc.
- Whisper (nhất là bản turbo) hay "bịa" chữ khi chỉ có nhạc nền. Prompt cho GLM phải coi transcript là nguồn có thể sai và chỉ tin thông tin khớp với hình hoặc metadata. GLM-5.3-Flash chưa rõ đọc chữ tiếng Việt trên màn hình tốt đến đâu, bộ test phải có video mà thông tin chỉ nằm trên chữ màn hình. Bảng xếp hạng OpenRouter đo lượng dùng, không đo chất lượng.
- **Dedupe sai** làm lẫn rating giữa các quán (gộp nhầm) hoặc phân mảnh rating (tách đôi); chưa có `place_id`/toạ độ nên không có nguồn đối chiếu bên ngoài.
- **Lạm dụng chi phí AI** khi đăng ký mở (tạo nhiều tài khoản để dùng Whisper/LLM miễn phí).
- **Dữ liệu cá nhân:** chat chữ gửi sang nhà cung cấp AI khi gọi MealMeal AI; quyền riêng tư giữa thư viện, thẻ quán trong nhóm và mức hiển thị dễ nhầm; nghĩa vụ theo Nghị định 13/2023/NĐ-CP.
- **Prompt injection** qua tin nhắn nhóm hoặc nội dung quán/video; **quấy rối** trong nhóm chat.
- Chat khoá app vào **một instance** cho đến khi thay bộ phát tin.
- Chỉ lưu metadata và kết quả trích xuất, không phát tán lại video gốc.
