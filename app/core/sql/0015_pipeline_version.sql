-- Phiên bản pipeline đã tạo ra kết quả của job: để biết video nào cần chạy lại sau khi pipeline được cải tiến
-- (xem extraction/reextract.py và `python -m app.cli reextract`). Job cũ = 0.
ALTER TABLE jobs ADD COLUMN pipeline_version INTEGER NOT NULL DEFAULT 0;
