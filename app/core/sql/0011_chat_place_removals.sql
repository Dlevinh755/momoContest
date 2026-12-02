-- Danh sách quán của nhóm chat: gỡ một quán khỏi danh sách mà không xoá tin nhắn.
-- Một dòng = "mọi thẻ của quán này có id <= upto_message_id đã bị gỡ"; thẻ gửi lại sau đó có id lớn hơn nên tự hiện lại.
-- Quán có shared_place_id thì khoá theo quán (message_id NULL); quán không có thì khoá theo id tin chứa thẻ (shared_place_id NULL).
CREATE TABLE conversation_place_removals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id),
    shared_place_id INTEGER,
    message_id INTEGER,
    upto_message_id INTEGER NOT NULL,
    removed_by INTEGER NOT NULL,
    removed_at TEXT NOT NULL
);
CREATE INDEX idx_place_removals_conversation ON conversation_place_removals(conversation_id);
