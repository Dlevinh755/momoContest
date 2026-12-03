-- Link quán dán vào chat (TikTok / YouTube / Facebook / Google Maps): mỗi link trong một tin nhắn là một dòng.
-- Trạng thái xử lý nằm ở đây (không sửa tin nhắn): pending → working → done | empty | failed | limited.
--   done    = đã xử lý xong, `added` thẻ quán mới đã được đăng vào cuộc trò chuyện
--   empty   = xong nhưng không có quán nào đăng được (không tìm thấy quán, hoặc quán chưa có địa chỉ: `skipped`)
--   failed  = tải/phân tích lỗi (`error` là câu tiếng Việt an toàn để hiện)
--   limited = hết hạn mức / chưa được dùng AI (`error` là lý do)
-- `already` = số quán đã có sẵn trong danh sách quán của cuộc trò chuyện nên không đăng lại.
CREATE TABLE chat_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id INTEGER NOT NULL REFERENCES messages(id),
    conversation_id INTEGER NOT NULL REFERENCES conversations(id),
    user_id INTEGER NOT NULL,
    url TEXT NOT NULL,
    platform TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('video', 'maps')),
    job_id TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    added INTEGER NOT NULL DEFAULT 0,
    already INTEGER NOT NULL DEFAULT 0,
    skipped INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_chat_links_message ON chat_links(message_id);
CREATE INDEX idx_chat_links_job ON chat_links(job_id, status);
