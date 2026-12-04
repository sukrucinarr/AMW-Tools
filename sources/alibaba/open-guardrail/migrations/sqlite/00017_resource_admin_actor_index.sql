-- +goose Up
CREATE INDEX IF NOT EXISTS resource_admin_actor ON resource_admin(actor_id, resource_type, resource_id);

-- +goose Down
DROP INDEX IF EXISTS resource_admin_actor;
