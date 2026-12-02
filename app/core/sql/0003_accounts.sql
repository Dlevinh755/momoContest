-- Đăng ký mở: email, xác minh email, token một lần (xác minh / đặt lại mật khẩu), cài đặt hệ thống.
ALTER TABLE users ADD COLUMN email TEXT;
ALTER TABLE users ADD COLUMN email_verified_at TEXT;
-- 'admin' = admin/CLI/bootstrap tạo (tin cậy); 'signup' = tự đăng ký (phải xác minh email mới dùng AI)
ALTER TABLE users ADD COLUMN source TEXT NOT NULL DEFAULT 'admin';
ALTER TABLE users ADD COLUMN terms_accepted_at TEXT;
CREATE UNIQUE INDEX idx_users_email ON users(email COLLATE NOCASE) WHERE email IS NOT NULL;

CREATE TABLE user_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    purpose TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT
);
CREATE INDEX idx_user_tokens_user ON user_tokens(user_id, purpose);

CREATE TABLE app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
