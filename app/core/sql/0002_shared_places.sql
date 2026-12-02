-- Quán dùng chung + quán đã lưu của từng người + rating.
-- Hai bảng cũ places/video_places chỉ có ghi, không nơi nào đọc (và trùng ý nghĩa với bảng mới) nên bỏ.
DROP TABLE IF EXISTS places;
DROP TABLE IF EXISTS video_places;

CREATE TABLE shared_places (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    norm_name TEXT NOT NULL,
    address TEXT,
    district TEXT,
    norm_district TEXT NOT NULL DEFAULT '',
    house_number TEXT,
    city TEXT,
    lat REAL,
    lon REAL,
    external_ids TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_shared_places_district ON shared_places(norm_district);

-- Quán A đã gộp vào quán B: rating/list/quán đã lưu trỏ về A vẫn tìm ra B
CREATE TABLE place_alias (
    alias_id INTEGER PRIMARY KEY,
    shared_place_id INTEGER NOT NULL REFERENCES shared_places(id),
    merged_at TEXT NOT NULL
);

CREATE TABLE user_places (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    shared_place_id INTEGER NOT NULL REFERENCES shared_places(id),
    stars INTEGER,
    comment TEXT,
    rated_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT,
    UNIQUE(user_id, shared_place_id)
);
CREATE INDEX idx_user_places_user ON user_places(user_id, deleted_at);

-- Quán đã lưu này đến từ video nào (job_id + vị trí trong job.result.places)
CREATE TABLE user_place_sources (
    user_place_id INTEGER NOT NULL REFERENCES user_places(id),
    user_video_id INTEGER NOT NULL REFERENCES user_videos(id),
    job_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    PRIMARY KEY (user_video_id, idx)
);
CREATE INDEX idx_user_place_sources_place ON user_place_sources(user_place_id);
CREATE INDEX idx_user_place_sources_job ON user_place_sources(job_id, idx);
