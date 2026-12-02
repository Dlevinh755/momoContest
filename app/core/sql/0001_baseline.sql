-- Schema ban đầu (gộp từ db.SCHEMA, users.SCHEMA, search.SCHEMA cũ). Toàn IF NOT EXISTS để DB cũ lên được.
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    status TEXT NOT NULL,
    result TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    url_hash TEXT,
    video_key TEXT,
    stage TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_url_hash ON jobs(url_hash);
CREATE INDEX IF NOT EXISTS idx_jobs_video_key ON jobs(video_key);
CREATE TABLE IF NOT EXISTS videos (
    url TEXT PRIMARY KEY,
    platform TEXT,
    video_id TEXT,
    metadata TEXT,
    transcript TEXT,
    stopped_at_tier INTEGER,
    job_id TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS places (
    place_id TEXT PRIMARY KEY,
    name TEXT,
    address TEXT,
    lat REAL,
    lon REAL,
    source TEXT
);
CREATE TABLE IF NOT EXISTS video_places (
    video_url TEXT NOT NULL,
    place_id TEXT,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS geo_cache (
    key TEXT PRIMARY KEY,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT,
    kind TEXT,
    model TEXT,
    tier INTEGER,
    cost_usd REAL,
    latency_ms INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_calls_created ON calls(created_at);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    display_name TEXT,
    is_admin INTEGER NOT NULL DEFAULT 0,
    disabled INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    last_login_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    user_agent TEXT
);
CREATE TABLE IF NOT EXISTS user_videos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    url TEXT NOT NULL,
    url_hash TEXT NOT NULL,
    job_id TEXT NOT NULL,
    note TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT,
    UNIQUE(user_id, url_hash)
);
CREATE INDEX IF NOT EXISTS idx_user_videos_user ON user_videos(user_id, updated_at);
CREATE TABLE IF NOT EXISTS user_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    type TEXT NOT NULL,
    job_id TEXT,
    data TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_user_events_user ON user_events(user_id, created_at);
CREATE TABLE IF NOT EXISTS place_vectors (
    key TEXT PRIMARY KEY,
    vec BLOB NOT NULL,
    created_at TEXT NOT NULL
);
