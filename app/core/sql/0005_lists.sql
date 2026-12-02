-- List quán, chia sẻ bằng link, quán lưu từ người khác.
CREATE TABLE lists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    description TEXT,
    -- private | friends | link ('link' = bạn bè thấy và ai có link cũng xem được)
    visibility TEXT NOT NULL DEFAULT 'private',
    show_ratings INTEGER NOT NULL DEFAULT 0,   -- kèm sao + nhận xét của chủ list khi người khác xem
    share_token TEXT,                          -- chỉ có khi visibility='link'; đổi/tắt thì link cũ chết
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE INDEX idx_lists_user ON lists(user_id, deleted_at);
CREATE UNIQUE INDEX idx_lists_token ON lists(share_token) WHERE share_token IS NOT NULL;

CREATE TABLE list_places (
    list_id INTEGER NOT NULL REFERENCES lists(id),
    user_place_id INTEGER NOT NULL REFERENCES user_places(id),
    position INTEGER NOT NULL,
    added_at TEXT NOT NULL,
    PRIMARY KEY (list_id, user_place_id)
);
CREATE INDEX idx_list_places_place ON list_places(user_place_id);

-- Link xem riêng một quán (user_places.visibility='link')
ALTER TABLE user_places ADD COLUMN share_token TEXT;
CREATE UNIQUE INDEX idx_user_places_token ON user_places(share_token) WHERE share_token IS NOT NULL;

-- Quán lưu từ list/link của người khác (không có video riêng): lấy dữ liệu từ vị trí (job_id, idx) của người chia sẻ
CREATE TABLE user_place_borrowed (
    user_place_id INTEGER PRIMARY KEY REFERENCES user_places(id),
    job_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    from_user_id INTEGER,
    created_at TEXT NOT NULL
);
