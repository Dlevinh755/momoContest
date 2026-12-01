# Ý tưởng: Quán ăn (restaurant) là đối tượng chính, mỗi review video trỏ tới một quán

> **Trạng thái:** chưa triển khai, chờ Google Places API (New) hoạt động lại (đang kẹt xác minh thanh toán).
> **Ghi lại:** 2026-12-02. Khi bật lại Google (`RESOLVER=google`), triển khai theo tài liệu này.

## Context
Hiện MealMeal lưu theo video: mỗi job có danh sách `places` trong JSON, giao diện "gom" quán bằng cách trải phẳng các video. Hai video về cùng một quán đang hiện thành hai thẻ.

Người dùng muốn:
- **Quán là đối tượng chính**, một quán có nhiều link.
- Sau này **gợi ý quán ngoài danh sách đã gửi**.

Các quyết định đã chốt:
- **Mỗi review là một đối tượng riêng, trỏ tới đúng một quán.** Video nói về 5 quán thì có 5 review.
- **Nhận diện cùng quán bằng Google `place_id`.** Không tự so khớp tên.
- **Người dùng gộp/tách được bằng tay.**

Hệ quả cần chấp nhận: khi Google Maps chưa hoạt động (đang kẹt thanh toán), **mỗi review tạm là một quán riêng**. Gộp chỉ xảy ra khi người dùng bấm "Gộp", hoặc tự động khi Google trả cùng `place_id`.

## Mô hình dữ liệu (SQLite, schema đặt trong module mới `app/restaurants.py`, giống cách `app/users.py` khai báo `SCHEMA`)

- **`restaurants`** (dùng chung toàn hệ thống, là nền cho gợi ý sau này):
  - Khoá và định danh: `id` (uuid), `google_place_id` (UNIQUE, có thể NULL).
  - Thông tin quán: `name`, `address`, `district`, `city`, `lat`, `lon`, `category`, `price_min`, `price_max`, `dishes` (JSON), `vibe_tags` (JSON).
  - Hai trường tổng hợp từ các review: `review_count`, `thumbnail`.
  - Quản lý: `merged_into` (NULL nếu còn hiệu lực), `created_at`, `updated_at`.
  - Các trường tổng hợp được tính lại mỗi khi review thay đổi, theo quy tắc ở hàm `recompute()` bên dưới.
- **`reviews`**:
  - `id`, `job_id`, `place_index`, `restaurant_id`, `created_at`, ràng buộc `UNIQUE(job_id, place_index)`.
  - Nội dung review (nhận xét, món, giá…) **không chép lại**: lấy từ `jobs.result.places[place_index]`, đã có sẵn.
- **`restaurant_merges`**: `from_id`, `to_id`, `user_id`, `kind` (`auto_place_id` / `manual_merge` / `manual_split`), `created_at`. Đây là nhật ký để admin hoàn tác khi cần, và là dữ liệu cải thiện việc nhận diện sau này.

**Quyền riêng tư:** user chỉ thấy quán có ít nhất một review từ video trong thư viện của mình, và **chỉ thấy các review của chính mình**. Bảng quán dùng chung nhưng không lộ ai đã lưu gì. Gộp/tách bằng tay có tác dụng toàn hệ thống (người dùng do admin cấp, số lượng nhỏ) và được ghi nhật ký.

## Luồng xử lý

1. **Gắn review khi job xong.** Trong `pipeline.run()` (`app/pipeline.py`), sau `db.save_video(...)`, gọi `restaurants.attach_job(job_id)`. Với mỗi quán có tên:
   - Nếu `place.place_id` bắt đầu bằng `google:` và đã có `restaurants.google_place_id` trùng → gắn review vào quán đó.
   - Ngược lại → tạo quán mới. Có `place_id` Google thì điền vào `google_place_id`.
   - Job dùng lại kết quả (`reused_from`) thì **không** tạo review mới, vì review thuộc job gốc. Thư viện của user vẫn trỏ tới job gốc qua `user_videos.job_id`.
2. **`recompute(restaurant_id)`**, tổng hợp lại từ các review:
   - Tên: chọn tên có độ tin cậy cao nhất.
   - Địa chỉ: chọn địa chỉ dài và cụ thể nhất.
   - Món và vibe: gộp lại, sắp theo số lần xuất hiện.
   - Giá: lấy giá thấp nhất và cao nhất.
   - Ảnh: thumbnail của review mới nhất.
3. **Gộp bằng tay** (`merge(from, into, user)`): chuyển toàn bộ review của `from` sang `into`, đặt `from.merged_into = into`, ghi `restaurant_merges` và `user_events`, rồi `recompute(into)`. Nếu cả hai quán đều có `google_place_id` khác nhau thì vẫn cho gộp (trường hợp chuỗi quán), giữ `place_id` của `into`.
4. **Tách bằng tay** (`split(review_id, user)`): tạo quán mới, chuyển review sang đó, ghi nhật ký, rồi `recompute` cả hai quán.
5. **Khi Google hoạt động lại:**
   - Lệnh CLI `restaurants resolve` duyệt các quán chưa có `google_place_id`.
   - Mỗi quán được tra bằng `places.resolve()` có sẵn, dùng cache `geo_cache`.
   - Nếu `place_id` trả về đã thuộc quán khác → gộp tự động (`kind=auto_place_id`).
   - Trước khi bật, xác minh bảng giá Text Search (gói IDs Only và gói Pro). Có thể chỉ lấy `places.id` nếu gói đó miễn phí, vì tên và địa chỉ đã có từ LLM.

## API (`app/api.py`)
- `GET /me/restaurants`: các quán có review thuộc thư viện của user, kèm danh sách review của chính user (url, thumbnail, title, review, giá, ngày lưu, `item_id` để xoá video).
- `POST /me/restaurants/{id}/merge` `{into_id}`: cả hai quán đều phải có review của user, nếu không trả 404.
- `POST /me/reviews/{id}/split`: review phải thuộc thư viện của user.
- `POST /me/search` (`app/search.py`): đổi đơn vị tìm kiếm từ "từng quán trong từng video" sang **quán đã tổng hợp**. `_library()` dựng ứng viên từ `restaurants`; `place_text()` dùng dữ liệu tổng hợp cộng nhận xét của các review. Kết quả trả về `restaurant_id`.
- Thêm các loại event vào `users.CLIENT_EVENTS` khi cần (ví dụ `restaurant_opened`). Các event phía server: `restaurant_merged`, `review_split`.

## Giao diện (`frontend/src/App.jsx`)
- **Danh sách:** mỗi thẻ là **một quán**. Thẻ hiện ảnh, tên, địa chỉ, giá, các món, và huy hiệu "3 video" khi có nhiều review.
- **"Xem mô tả" mở ra:**
  - Danh sách review: ảnh nhỏ, tiêu đề video, nhận xét, link, nút xoá video, nút "Tách ra quán riêng".
  - Nút "Gộp với quán…": mở ô tìm theo tên trong danh sách quán của user, chọn một quán để gộp.
- **Video đang xử lý / lỗi:** giữ nguyên như hiện tại.
- **Kết quả "Hỏi MealMeal":** hiển thị bằng chính thẻ quán mới.

## CLI (`app/cli.py`)
- `restaurants backfill`: tạo quán và review cho các job `done`/`partial` đã có.
- `restaurants resolve`: dùng khi Google hoạt động lại.

## Tái sử dụng
- `places.resolve`, `places.norm`, `geo_cache` (`app/places.py`)
- `search.vectors` / `place_vectors` (cache embedding)
- `users.list_library`, `users.owns_job`, `users.log_event`
- Mẫu import muộn schema trong `db.init_db()` (`app/db.py`)

## Nền cho gợi ý quán ngoài danh sách (chưa làm trong plan này)
Kho `restaurants` dùng chung, cùng với `user_events` (search, maps_opened, details_opened) và embedding có sẵn, cho phép:
- Gợi ý theo nội dung: so "khẩu vị" của user với embedding các quán người khác đã lưu.
- Gợi ý theo cộng đồng khi có nhiều user hơn.
- Chỉ hiện thông tin quán và video công khai, không lộ người lưu.

## Kiểm tra
- **Pytest `tests/test_restaurants.py`:**
  - attach tạo đúng một review mỗi quán.
  - Hai job có cùng `google:` place_id thì vào chung một quán.
  - Job `reused_from` không tạo review trùng.
  - merge/split và `recompute` cho ra tên, món, giá, số review đúng.
  - Quyền riêng tư: user B không thấy review của user A, và không gộp được quán không có review của mình (404).
  - Backfill chạy hai lần không tạo trùng.
- **Cập nhật test có sẵn:** sửa `tests/test_search.py` theo đơn vị quán. `python -m uv run pytest` phải pass hết.
- **Dữ liệu thật:** chạy `python -m uv run python -m app.cli restaurants backfill` trên `momo.db`. Kiểm tra 3 quán hiện có ra 3 restaurant.
- **Trình duyệt** (server thử nghiệm port 8001 với bản sao DB và user test tạm, như các lần trước): gộp 2 quán bằng tay → thấy "2 video"; tách lại → về 2 thẻ; "Hỏi MealMeal" vẫn trả về quán.
- **Cập nhật tài liệu:** sửa `CLAUDE.md` phần Architecture.
