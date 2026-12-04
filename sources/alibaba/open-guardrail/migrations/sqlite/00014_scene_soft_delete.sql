-- +goose Up
ALTER TABLE scene ADD COLUMN deleted_at DATETIME;
ALTER TABLE scene ADD COLUMN created_at DATETIME;
ALTER TABLE scene ADD COLUMN updated_by TEXT;
ALTER TABLE scene ADD COLUMN updated_at DATETIME;

-- +goose Down
ALTER TABLE scene DROP COLUMN deleted_at;
ALTER TABLE scene DROP COLUMN created_at;
ALTER TABLE scene DROP COLUMN updated_by;
ALTER TABLE scene DROP COLUMN updated_at;
