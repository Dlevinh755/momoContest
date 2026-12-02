-- Bình chọn: hạn giờ tuỳ chọn (tự đóng) và liên kết với bản nháp do MealMeal AI soạn (mỗi bản nháp chỉ tạo được một bình chọn).
ALTER TABLE polls ADD COLUMN closes_at TEXT;
ALTER TABLE polls ADD COLUMN draft_message_id INTEGER;
CREATE INDEX idx_polls_due ON polls(status, closes_at);
