CREATE TABLE IF NOT EXISTS api_keys (
    api_key_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    token_hash TEXT NOT NULL UNIQUE,
    is_admin BOOLEAN NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT 1,
    created_at TIMESTAMP NOT NULL,
    last_used_at TIMESTAMP,
    created_by_user_id INTEGER,
    FOREIGN KEY (created_by_user_id) REFERENCES users (user_id) ON DELETE SET NULL ON UPDATE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_api_keys_token_hash ON api_keys (token_hash);
