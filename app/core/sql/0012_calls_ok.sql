-- Ghi cả cuộc gọi model bị lỗi (ok=0, cost_usd=0) để tính tỷ lệ lỗi
ALTER TABLE calls ADD COLUMN ok INTEGER NOT NULL DEFAULT 1;
