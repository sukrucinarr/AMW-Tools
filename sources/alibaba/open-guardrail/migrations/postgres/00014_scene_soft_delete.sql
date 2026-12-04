-- +goose Up
ALTER TABLE scene ADD COLUMN deleted_at TIMESTAMPTZ;
ALTER TABLE scene ADD COLUMN created_at TIMESTAMPTZ;
ALTER TABLE scene ADD COLUMN updated_by TEXT;
ALTER TABLE scene ADD COLUMN updated_at TIMESTAMPTZ;

-- +goose Down
ALTER TABLE scene DROP COLUMN deleted_at;
ALTER TABLE scene DROP COLUMN created_at;
ALTER TABLE scene DROP COLUMN updated_by;
ALTER TABLE scene DROP COLUMN updated_at;
