-- +goose Up
DROP INDEX uk_policy_scene_spec_key;
ALTER TABLE policy DROP COLUMN spec_key;
ALTER TABLE policy ADD COLUMN source_key TEXT CHECK(source_key IS NULL OR length(source_key)<=64);
ALTER TABLE policy ADD COLUMN source_json TEXT CHECK(source_json IS NULL OR length(source_json)<=1024);

-- +goose Down
ALTER TABLE policy ADD COLUMN spec_key TEXT;
CREATE UNIQUE INDEX uk_policy_scene_spec_key ON policy(workspace_id,project_id,scene_key,spec_key);
ALTER TABLE policy DROP COLUMN source_json;
ALTER TABLE policy DROP COLUMN source_key;
