-- Bạn bè, lời mời, chặn, báo cáo, link mời cá nhân, quyền riêng tư.
-- Bạn bè hai chiều: lưu một dòng cho mỗi cặp, luôn user_a < user_b.
CREATE TABLE friendships (
    user_a INTEGER NOT NULL REFERENCES users(id),
    user_b INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_a, user_b),
    CHECK (user_a < user_b)
);
CREATE INDEX idx_friendships_b ON friendships(user_b);

-- Lời mời đang chờ; chấp nhận/từ chối/huỷ thì xoá dòng
CREATE TABLE friend_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_user INTEGER NOT NULL REFERENCES users(id),
    to_user INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    UNIQUE (from_user, to_user)
);
CREATE INDEX idx_friend_requests_to ON friend_requests(to_user);

CREATE TABLE blocks (
    blocker INTEGER NOT NULL REFERENCES users(id),
    blocked INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    PRIMARY KEY (blocker, blocked)
);
CREATE INDEX idx_blocks_blocked ON blocks(blocked);

CREATE TABLE user_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reporter_id INTEGER NOT NULL REFERENCES users(id),
    reported_id INTEGER NOT NULL REFERENCES users(id),
    reason TEXT NOT NULL,
    detail TEXT,
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    resolved_by INTEGER
);
CREATE INDEX idx_user_reports_open ON user_reports(resolved_at, created_at);

-- Mỗi người một link/mã mời cá nhân (đổi được)
CREATE TABLE invite_links (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    code TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

-- Cài đặt riêng tư chung của tài khoản: 'friends' (mặc định) hoặc 'private'
CREATE TABLE user_settings (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    default_visibility TEXT NOT NULL DEFAULT 'friends'
);

-- Ghi đè theo từng quán đã lưu: NULL = theo cài đặt chung
ALTER TABLE user_places ADD COLUMN visibility TEXT;
