-- +goose Up
-- Keep version 12 available for installations that applied it before the
-- draft Run snapshot migration was consolidated into version 11.
SELECT 1;
