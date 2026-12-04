-- +goose Up
CREATE TABLE resource_admin (
 id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
 resource_type TEXT NOT NULL,
 resource_id TEXT NOT NULL,
 actor_id TEXT NOT NULL,
 created_by TEXT NOT NULL,
 created_at DATETIME NOT NULL,
 UNIQUE(resource_type, resource_id, actor_id)
);
ALTER TABLE policy DROP COLUMN maintainers_json;

-- +goose Down
ALTER TABLE policy ADD COLUMN maintainers_json TEXT;
DROP TABLE resource_admin;
