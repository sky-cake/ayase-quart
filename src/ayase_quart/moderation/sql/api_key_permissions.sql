CREATE TABLE IF NOT EXISTS api_key_permissions (
    api_key_permission_id INTEGER PRIMARY KEY AUTOINCREMENT,
    api_key_id INTEGER NOT NULL,
    permission_name TEXT NOT NULL,
    UNIQUE (api_key_id, permission_name),
    FOREIGN KEY (api_key_id) REFERENCES api_keys (api_key_id) ON DELETE CASCADE ON UPDATE CASCADE
);
