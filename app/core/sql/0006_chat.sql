-- Chat 1-1 và nhóm: cuộc trò chuyện, thành viên, tin nhắn (chữ / thẻ quán / hệ thống), báo cáo tin nhắn.
CREATE TABLE conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,                 -- direct | group (1-1 là nhóm 2 người, cùng mô hình)
    name TEXT,                          -- chỉ nhóm
    created_by INTEGER,
    direct_key TEXT UNIQUE,             -- 'a:b' (a<b) cho 1-1, để mỗi cặp bạn chỉ có một cuộc trò chuyện
    join_token TEXT,                    -- link mời vào nhóm; NULL = tắt
    created_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE UNIQUE INDEX idx_conversations_join ON conversations(join_token) WHERE join_token IS NOT NULL;

CREATE TABLE conversation_members (
    conversation_id INTEGER NOT NULL REFERENCES conversations(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    role TEXT NOT NULL DEFAULT 'member',        -- owner | member
    joined_at TEXT NOT NULL,
    last_read_message_id INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (conversation_id, user_id)
);
CREATE INDEX idx_conversation_members_user ON conversation_members(user_id);

CREATE TABLE messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,       -- tăng đơn điệu toàn hệ thống: dùng làm Last-Event-ID của SSE
    conversation_id INTEGER NOT NULL REFERENCES conversations(id),
    sender_id INTEGER,                          -- NULL = tin hệ thống; 0 = người dùng đã xoá tài khoản
    kind TEXT NOT NULL,                         -- text | place | system
    body TEXT,
    payload TEXT,                               -- JSON: thẻ quán (bản chụp lúc gửi)
    created_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE INDEX idx_messages_conversation ON messages(conversation_id, id);

CREATE TABLE message_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reporter_id INTEGER NOT NULL,
    conversation_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    reported_id INTEGER,                        -- người gửi tin bị báo cáo
    reason TEXT NOT NULL,
    detail TEXT,
    context TEXT,                               -- JSON: tin bị báo cáo + vài tin trước đó (chụp lúc báo cáo)
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    resolved_by INTEGER
);
CREATE INDEX idx_message_reports_open ON message_reports(resolved_at, created_at);
CREATE INDEX idx_message_reports_conv ON message_reports(conversation_id, resolved_at);
