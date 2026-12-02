-- Người dùng chọn lại chi nhánh / sửa tên, địa chỉ quán, hoặc xác nhận kết quả của AI.
-- Sửa là theo từng người (không đổi shared_places hay kết quả job của người khác).
--   correction   JSON các trường ghi đè lên dữ liệu của job: name, resolved_name, address, resolved_address,
--                lat, lon, place_id, maps_url (+ "source": "self" | "friend")
--   confirmed_at thời điểm người dùng xác nhận (hoặc sửa); NULL = chưa xác nhận
ALTER TABLE user_places ADD COLUMN correction TEXT;
ALTER TABLE user_places ADD COLUMN confirmed_at TEXT;
