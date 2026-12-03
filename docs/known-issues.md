# Vấn đề còn tồn đọng và các đánh đổi (để xử lý sau)

Ghi lại những gì phát hiện hoặc chấp nhận đánh đổi trong đợt làm P1 đến P4, sửa lỗi DNS và lỗi bỏ sót địa chỉ cuối video (2026-12-03). Mỗi mục có: tác động, đánh đổi đã chọn, và hướng xử lý đề xuất. Mục nào xử lý xong thì xoá khỏi file này và ghi vào `CLAUDE.md` nếu là quy ước kỹ thuật.

Ưu tiên: **A** = ảnh hưởng chất lượng dữ liệu hoặc quyết định sản phẩm, nên làm sớm · **B** = nên làm khi có người dùng thật · **C** = để ý, chưa cần làm.

---

## A. Chất lượng dữ liệu và quyết định sản phẩm

### A1. Môi trường chạy `RESOLVER=none`: quán từ video không có toạ độ và `place_id`
- **Cập nhật 2026-12-03 (chủ dự án báo): API Google Maps bị chặn ở khu vực Việt Nam nên KHÔNG dùng được `RESOLVER=google`; chưa có cách khắc phục.** Hệ quả: đề xuất "bật Google" bên dưới tạm bỏ; quán từ video sẽ tiếp tục thiếu `place_id` / toạ độ, nên độ chính xác phải dựa vào chính pipeline trích xuất (xem A7) và vào bước người dùng xác nhận (P2). Chưa kiểm tra từ đây lỗi cụ thể của Google (key bị từ chối, vùng thanh toán, hay chặn theo IP máy chủ).
- **Hướng thay thế chưa kiểm chứng (cần thử trước khi tin):** nhà cung cấp bản đồ Việt Nam có API tra cứu địa điểm (ví dụ Goong, VietMap), hoặc tự host Nominatim / Photon trên dữ liệu OSM Việt Nam. Resolver nằm sau giao diện `Resolver` nên thêm một bộ điều hợp mới không đụng pipeline.
- **Thấy ở đâu:** `.env` đặt `RESOLVER=none`. Chạy video @1phutsaigon ra quán có tên và địa chỉ nhưng `place_id`, `lat`, `lon`, `match`, `candidates` đều trống.
- **Tác động:**
  - Nhãn "Chưa xác nhận" và bộ chọn chi nhánh (P2) **không bao giờ hiện**, vì `confirmation()` khi tắt resolver chỉ xét độ tin cậy.
  - **Bản đồ (P6) gần như trống** cho quán từ video; chỉ quán thêm tại chỗ hoặc từ link Maps mới có toạ độ.
  - Nút "Mở Google Maps" chỉ tìm theo chữ tên + địa chỉ.
- **Đánh đổi:** `RESOLVER=google` tốn tiền theo từng lần tra (có cache `geo_cache`); `nominatim` miễn phí nhưng thiếu nhiều quán Việt Nam và khớp tên kém (xem A4).
- **Đề xuất:** bật `google` ở môi trường thật; đo trước bằng bộ kiểm thử P5 (tỉ lệ khớp `place_id`, chi phí). Có thể thêm bước "tra toạ độ bằng OSM từ địa chỉ" cho quán đã có địa chỉ nhưng chưa có toạ độ (miễn phí, chỉ để vẽ bản đồ, không dùng làm nhận diện).

### A2. Độ tin cậy 0,9 dù model đọc sai tên đường
- **Thấy ở đâu:** ở 360p, "Tuệ Tĩnh" bị đọc thành "Tỉnh lộ 10" / "Tú Xương" / "Tư Thị" mà `confidence` vẫn 0,9. Ở 720p đúng 4/4 lần, nhưng không có gì đảm bảo với chữ cách điệu khác.
- **Tác động:** địa chỉ sai nhưng trông chắc chắn; người dùng khó biết để kiểm tra.
- **Đánh đổi:** chưa có cách rẻ để kiểm chứng địa chỉ đọc từ hình ảnh (cần resolver hoặc người dùng).
- **Đề xuất:**
  - Địa chỉ chỉ có nguồn `onscreen` và không khớp resolver thì coi là "chưa xác nhận" (hiện nhãn P2) dù `confidence` cao.
  - Hoặc đọc hai lần (khung đuôi riêng, độ phân giải cao) rồi so sánh, khác nhau thì hạ độ tin cậy.
  - Đưa vào bộ kiểm thử P5 một nhóm "chữ cách điệu / địa chỉ cuối video" để đo tỉ lệ đọc đúng.

### A3. Nâng 360p lên 720p cho tầng 3: tốn gấp đôi, sát mục tiêu chi phí
- **Thấy ở đâu:** `VIDEO_HEIGHT` 360 → 720. Chi phí tầng 3 khoảng 0,0002–0,0003 → 0,0004–0,0006 USD; cả pipeline trên video thử ≈ 0,00085–0,00097 USD (mục tiêu `≤ 0,001`).
- **Tác động:** nếu nhiều video phải lên tầng 3 thì chi phí trung bình vượt mục tiêu; trần `DAILY_BUDGET_USD` chạm sớm hơn.
- **Đánh đổi:** 540p đúng tên đường 2/4 lần, 720p đúng 4/4 lần; chọn 720p vì sai tên đường làm sai cả quán.
- **Đề xuất:** khung đuôi (nơi hay có địa chỉ) giữ 720p, khung thân hạ 360p–480p (cần ghép hai nguồn hoặc gửi một số khung dạng ảnh); đo lại chi phí trung bình trên bộ 25 video. Có thể đặt lại bằng `VIDEO_HEIGHT` trong `.env`.

### A4. Nominatim (OSM) yếu với địa chỉ Việt Nam
- **Thấy ở đâu:** thêm quán tại chỗ bằng địa chỉ "534 Vĩnh Khánh, Quận 4" không ra toạ độ; địa chỉ OSM dùng tên phường mới, thường không có "Quận".
- **Tác động:** quán thêm bằng địa chỉ gõ tay hay chỉ có chữ, không có toạ độ, nên không lên bản đồ.
- **Đánh đổi:** miễn phí và không cần khoá API, nhưng độ phủ thấp; instance công cộng giới hạn 1 request/giây, cấm gợi ý khi gõ, và dùng chung cả app.
- **Đề xuất:** khi lượng dùng tăng thì tự host hoặc dùng nhà cung cấp OSM trả phí; hoặc dùng Google Geocoding riêng cho quán thêm thủ công nếu chấp nhận chi phí nhỏ. Giữ hạn mức 50 quán/người/ngày.

### A7. Cần cải thiện pipeline trích xuất: chính xác hơn, nhanh hơn, rẻ hơn (chủ dự án yêu cầu 2026-12-03)
- **Vì sao gấp:** Google resolver không dùng được (A1) nên không có "đáp án ngoài" để kiểm tra tên / địa chỉ; chất lượng phụ thuộc hoàn toàn vào model và các tầng. Ba mục tiêu kéo nhau: tầng 3 (hình 720p) chính xác nhất nhưng đắt nhất và chậm nhất (A2, A3).
- **Mục tiêu đo (đã có sẵn trong `INTENT.md`):** ≥ 90% đúng tên quán, ≥ 80% đúng địa chỉ, ≤ 0,001 USD mỗi video; thêm độ trễ trung bình do `extraction_finished.latency_s` ghi.
- **Đã có đánh giá đầu tiên (2026-12-03, 7 video TikTok thật):** xem `docs/pipeline-eval-2026-12-03.md` (phát hiện F1-F8: audio-only của TikTok mất giọng, tầng 2 dừng khi thiếu địa chỉ, bài ảnh `/photo/` chưa hỗ trợ...) và bộ case `bench/cases.jsonl` (chạy bằng `python -m bench.probe`).
- **Chưa làm được đúng cách vì thiếu thước đo:** `bench/testset.jsonl` còn trống (CAP-04); `bench/cases.jsonl` mới có 7 video. Mọi thay đổi pipeline cần chạy lại trên bộ ~25 video thật trước và sau; nếu không thì không biết cải tiến hay làm hỏng.
- **Việc đề xuất (chưa làm, xếp theo giá trị / chi phí):**
  1. Lấy số đo thật từ bảng `calls` và event `extraction_finished` trên server: tầng nào dừng nhiều nhất, chi phí và độ trễ mỗi tầng, tỉ lệ `needs_review` (không cần thêm video).
  2. Địa chỉ chỉ đọc từ hình (`onscreen`) thì đọc hai lần hoặc hạ độ tin cậy (A2).
  3. Giảm chi phí tầng 3: khung đuôi giữ 720p, khung thân hạ độ phân giải (A3); tầng 2 tải bản gộp cho TikTok (B2).
  4. Tăng tốc: tầng 1 chạy song song với tải âm thanh (đã có); xem lại số khung gửi và `ASR_SPEED`.
  5. Lấy thêm top bình luận để xác thực review: xem `docs/ideas/comments-verify.md` (mục tiêu là cả YouTube, TikTok, Facebook và Google Maps; hiện chỉ YouTube có đường rõ ràng; để sau).
- **Cách làm an toàn:** mỗi thay đổi đo trên cùng bộ video, ghi chi phí và độ chính xác trước và sau vào `reports/` (lệnh `bench.run`).

### A6. Bản đồ: độ phủ vị trí thấp, vị trí ước lượng có thể lệch (P6)
- **Thấy ở đâu:** thử với DB mẫu, tra OSM cho 3 quán có địa chỉ chỉ ra được 1 (ghim viền đứt gần Bến Thành); 2 quán còn lại thành "chưa có vị trí". Chỉ quán có `place_id` (resolver Google), GPS hoặc link Maps mới có vị trí chính xác.
- **Đánh đổi:** ghim ước lượng (OSM tra theo địa chỉ) cho bản đồ đầy hơn nhưng có thể lệch cả khu phố; chọn vẽ khác (viền đứt) và nói rõ thay vì ẩn đi. Kết quả OSM ngoài Việt Nam bị bỏ.
- **Đề xuất:** bật resolver Google để có toạ độ chính xác (A1); đo tỉ lệ có vị trí bằng lệnh `coverage` của P5; với quán chưa có vị trí cho người dùng tự đặt ghim bằng cách thêm lại tại chỗ.

### A5. Kết quả trích xuất được cache theo link, cải tiến pipeline không áp dụng cho video cũ (đã có công cụ chạy lại, 2026-12-03)
- **Đã làm:** `jobs.pipeline_version` (migration 0015, hằng `pipeline.PIPELINE_VERSION`, job cũ = 0) và lệnh `python -m app.cli reextract` (mặc định chỉ xem trước; `--apply` sao lưu DB rồi chạy lại, dừng khi chạm `--max-cost`). Chạy lại **tại chỗ và giữ nguyên chỉ số quán** (sao, bình luận, danh sách gắn với quán qua `(job_id, idx)`): quán mới khớp quán cũ thì ghi vào đúng chỗ cũ, quán chưa khớp nối cuối, quán cũ không bao giờ bị xoá. Chi tiết trong `CLAUDE.md`.
- **Còn lại:** (1) lệnh chỉ chạy khi admin gọi, chưa có nút trên web; (2) khi chạy lại, tên / địa chỉ chỉ bị thay nếu lần đọc mới tự tin ít nhất bằng lần cũ, nhưng độ tin cậy do chính model tự báo nên không phải thước đo chắc chắn; (3) tên trong `shared_places` không được cập nhật (chỉ điền địa chỉ còn trống), nên một quán đổi tên sau khi chạy lại vẫn có thể được gộp theo tên cũ ở người khác; (4) phải nhớ tăng `PIPELINE_VERSION` mỗi khi cải tiến pipeline thì lệnh mới thấy video cần chạy lại.

---

## B. Vận hành và độ bền

### B1. DNS của libcurl trên Windows có card mạng ảo
- **Nguyên nhân gốc:** c-ares trong `curl_cffi` đọc DNS giả `fec0:0:0:ffff::1-3` của VirtualBox/OpenVPN/WSL, treo ngẫu nhiên (~70%).
- **Cách chữa hiện tại:** `CURL_DNS_SERVERS=8.8.8.8,1.1.1.1` ép DNS cho mọi kết nối `curl_cffi` (`fetch.configure_curl_dns`, patch `Curl.__init__`).
- **Đánh đổi:** bỏ qua DNS nội bộ/công ty (không dùng được nếu cần phân giải tên nội bộ); phụ thuộc cấu trúc nội bộ của `curl_cffi` nên có thể vỡ khi nâng phiên bản (đã có test khoá hành vi, nhưng sẽ báo đỏ khi vỡ).
- **Đề xuất:** chữa ở gốc bằng cách xoá DNS giả trên các card ảo (`netsh interface ipv6 delete dnsservers ...`), hoặc theo dõi bản `curl_cffi` có tuỳ chọn DNS chính thức. Trên Railway/Linux để trống.
- **Liên quan:** mỗi lần tải thử 3 lần × 20 giây chờ DNS nên người dùng đợi ~1 phút mới thấy lỗi; có thể giảm `socket_timeout` cho bước metadata.

### B2. TikTok: tầng 2 tải bản gộp hình + tiếng (đã đổi 2026-12-03, chờ đo trên server)
- **Vì sao đổi:** luồng audio-only của TikTok có thể không có giọng đọc (chỉ nhạc nền), Whisper bịa "Hãy subscribe..." và mất cả tên quán nói trong video (đánh giá F1, `docs/pipeline-eval-2026-12-03.md`). Nên `fetch.download_audio` giờ lấy bản gộp tốt nhất (`MUXED_FORMAT`, 3-20 MB); vì file có hình nên tầng 3 dùng lại, không tải lần hai.
- **Đánh đổi:** tầng 2 tải nặng hơn (vài MB thay vì ~1,4 MB); `VIDEO_FORMAT` có điều kiện `height<=360/480` vẫn không bao giờ khớp TikTok (chiều cao 1024-1920) nên luôn lấy bản tốt nhất.
- **Còn lại:** chọn bản 540p/720p h264 để nhẹ hơn; kiểm tra giả định này với Facebook và YouTube (hai nền tảng đó vẫn dùng luồng audio-only).

### B3. Quá nhiều thay đổi chưa commit, trộn lẫn nhiều phiên
- Working tree gồm P1, P2, P3, P4, OPS-03 và hai bản sửa lỗi; không có commit nào. Rủi ro mất công hoặc khó tách khi cần hoàn tác.
- **Đề xuất:** commit theo từng phần (P1, P2, P3, P4, OPS-03, sửa DNS, sửa lấy khung hình) trước khi làm tiếp.

### B4. Job lỗi bị giữ lại làm lịch sử
- Gửi lại link lỗi tạo job mới, job cũ giữ nguyên (để tính tỷ lệ thành công). Chưa có chính sách xoá/lưu trữ nên bảng `jobs` sẽ phình.
- **Đề xuất:** dọn job lỗi cũ hơn N ngày sau khi đã tổng hợp thống kê.

### B5. Chạy một instance và Nominatim dùng chung
- Hạn mức Nominatim (1 request/giây) là khoá trong một tiến trình; nhiều instance sẽ vượt. Khớp với ràng buộc một instance của chat (xem `INTENT.md`).

---

## C. Thiết kế và chất lượng tính năng

### C7. Bản đồ (P6): các giới hạn đã chấp nhận
- Kết quả tra OSM lưu theo từng người (`user_place_geo`), cùng một quán của nhiều người bị tra lại (không tốn thêm request nhờ `geo_cache`).
- Lần tra không ra được ghi nhận và không tự thử lại với cùng địa chỉ; chỉ tra lại khi địa chỉ đổi.
- Bản đồ hiển thị mọi quán đã lưu (không theo bộ lọc loại quán), chưa gom nhóm ghim khi quá dày, chưa có "quán gần tôi".
- Tile công cộng của OpenStreetMap: dùng vừa phải, có ghi công; khi đông người dùng cần đổi nhà cung cấp tile (`VITE_TILE_URL`). Mỗi lần xem bản đồ trình duyệt gửi vùng đang xem tới máy chủ tile (OSM); nên nhắc trong chính sách quyền riêng tư.
- Hạn mức tra vị trí: 15 lần mỗi ngày mỗi người (mỗi lần tối đa 8 quán).

### C1. Quán thêm thủ công luôn là quán dùng chung mới (không gộp)
- Nhiều người thêm cùng một sạp lề đường thì ra nhiều quán dùng chung; sao của bạn bè và điểm trung bình không cộng được; Khám phá có thể gợi ý trùng.
- **Đánh đổi:** gộp nhầm nặng hơn tách đôi (quy tắc sẵn có).
- **Đề xuất:** gộp khi cùng toạ độ (trong ~25 m) và tên giống, sau khi có dữ liệu thật để đo tỉ lệ gộp nhầm.

### C2. Chia sẻ là sao chép dữ liệu, không đồng bộ
- Quán thủ công chia sẻ cho bạn bè thì họ nhận bản sao; sửa địa chỉ sau đó không lan sang. Tương tự lựa chọn chi nhánh gửi kèm (`source: friend`).
- **Đề xuất:** chấp nhận ở giai đoạn này; ghi rõ trong giao diện nếu người dùng thắc mắc.

### C3. Tìm kiếm không thấy dữ liệu đã sửa
- `assistant/search.py` đọc dữ liệu gốc của job, không phải bản đã gộp lựa chọn chi nhánh của người dùng; quán thủ công tên "Quán chưa đặt tên" kém khi tìm theo nghĩa.
- **Đề xuất:** đưa `shared.list_places` (đã gộp lựa chọn) làm nguồn duy nhất cho tìm kiếm; bỏ qua tên mặc định khi tạo embedding.

### C4. `needs_review` (cấp video) và "Chưa xác nhận" (cấp quán) chưa thống nhất
- Một quán sạp lề đường không có địa chỉ trong video vẫn được lưu bình thường, không nhãn nào cảnh báo thiếu địa chỉ (khi `RESOLVER=none`). Xem A1 và A2.

### C5. Logo nền tảng vẽ tay, không phải logo chính thức
- Chấp nhận cho giai đoạn này; nếu công khai rộng cần xem hướng dẫn thương hiệu của từng nền tảng.

### C6. Đường dẫn link Google Maps dễ vỡ
- Đọc tên/toạ độ từ địa chỉ đích của link; Google đổi định dạng hoặc chặn IP máy chủ (trang đồng ý cookie, captcha) thì lỗi. Chỉ nhận link một quán; không nhận danh sách đã lưu.
- **Đề xuất:** theo dõi tỉ lệ lỗi của `from-maps-link` qua event; thêm vài link mẫu thật vào bộ kiểm thử.
- **Link `share.google/...` (nút Chia sẻ của ứng dụng Google / Tìm kiếm, thường dán qua Facebook dưới dạng `l.facebook.com/l.php?u=...`):** đã nhận (2026-12-03). Đi theo `share.google` → `google.com/share.google?q=` → `google.com/search?q=<tên>&kgmid=...`; trang đích chỉ cho TÊN quán, không có toạ độ. Nếu OSM không tra được tên đó (thường gặp với quán nhỏ, ví dụ "Dooing Coffee Lab") thì báo lỗi nói rõ tên quán và bảo dùng Chia sẻ trong Google Maps (`maps.app.goo.gl`). Lỗi này trả kèm `place_name` (detail dạng đối tượng, `api.js` đưa vào `ApiError.extra`) để giao diện hiện nút "Mở trong Google Maps" (tìm theo tên) trong thông báo, người dùng bấm Chia sẻ ở đó để lấy link có toạ độ (giải pháp tạm, 2026-12-03). Quán chỉ-có-tên không lưu được vì `create_manual` cần toạ độ hoặc địa chỉ; nếu muốn lưu cả khi chưa có vị trí thì phải đổi quy tắc đó (bản đồ, chia sẻ, tìm kiếm đều đang giả định có vị trí hoặc địa chỉ).

### C8. Giao diện desktop (từ 1024px) mới có phần khung chính
- Đã có: thanh đen, danh sách, bản đồ liên động, Chat 2 ô (từ 1280px), các panel trong vùng làm việc, "Thêm quán" dạng hộp thoại giữa màn (xem `CLAUDE.md`, mục Frontend layout).
- Chưa làm: trang chia sẻ công khai `/l/…` `/p/…`, màn đăng nhập/đặt lại mật khẩu, Admin và Bạn bè vẫn là một cột `max-w-3xl` (chưa tận dụng chiều ngang); biểu tượng ứng dụng và `og-share.png` chưa vẽ lại theo kiểu tag; chưa thử trên màn thật > 1920px và với bàn phím (Tab/Escape trong vùng làm việc, Escape chưa đóng panel).
- Cột danh sách vẫn cuộn theo cột; nút Bản đồ ở thanh đen khi đang ở bản đồ không làm gì thêm.

---

## D. Chưa kiểm chứng trên thiết bị thật
- **GPS trên điện thoại:** khung trình duyệt trong app từ chối quyền vị trí; chỉ thử được đường báo lỗi.
- **PWA nhận "Chia sẻ" trên Android:** chỉ thử đường mở `/share-target` bằng trình duyệt; service worker không chạy trong khung thử. Cần thử trên máy Android thật qua HTTPS.
- **Link Google Maps rút gọn:** chỉ có test với phản hồi giả; mới thử thật với link đầy đủ.
- **Thẻ Admin của OPS-03 và màn "Danh sách quán" của P4:** hai phiên riêng làm; chưa ai xem bằng mắt thẻ Admin.
- **Tài liệu backlog gốc:** vẫn cần sửa dòng SOC-02 (khôi phục 5 tiêu chí) và CAP-01 theo `docs/backlog-status.md`.

## E. Việc vặt
- `.env.example` trộn kết thúc dòng CRLF và LF (do thêm dòng mới); `.env` có thể giống vậy.
- Ghi chú cũ trong tài liệu về "TikTok gộp sẵn hình + tiếng" đã sửa ở `CLAUDE.md`; kiểm tra `PLAN.md` và `docs/` còn sót.
