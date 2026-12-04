package storage

import (
	"context"
	"database/sql"

	"github.com/alibaba/open-guardrail/internal/application/workspace"
)

func (s *Store) WorkspaceProject(ctx context.Context, workspaceID, projectID string) (string, error) {
	query := "SELECT w.workspace_id, p.project_id FROM workspace w JOIN project p ON p.workspace_id=w.id WHERE w.workspace_id=$1"
	args := []any{workspaceID}
	if projectID != "" {
		query += " AND p.project_id=$2"
		args = append(args, projectID)
	}
	rows, err := s.db.QueryContext(ctx, query+" LIMIT 2", args...)
	if err != nil {
		return "", err
	}
	defer rows.Close()
	var selected string
	var found bool
	for rows.Next() {
		var storedWorkspaceID, storedProjectID string
		if err := rows.Scan(&storedWorkspaceID, &storedProjectID); err != nil {
			return "", err
		}
		if storedWorkspaceID != workspaceID || (projectID != "" && storedProjectID != projectID) {
			return "", workspace.ErrNotFound
		}
		if found {
			return "", workspace.ErrProjectRequired
		}
		selected = storedProjectID
		found = true
	}
	if err := rows.Err(); err != nil {
		return "", err
	}
	if selected == "" {
		return "", workspace.ErrNotFound
	}
	return selected, nil
}

func (s *Store) Workspaces(ctx context.Context) ([]workspace.Entry, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT w.workspace_id,w.name,p.project_id,p.name
 FROM workspace w LEFT JOIN project p ON p.workspace_id=w.id ORDER BY w.id,p.id`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	result := []workspace.Entry{}
	for rows.Next() {
		var entry workspace.Entry
		var projectID, projectName sql.NullString
		if err := rows.Scan(&entry.ID, &entry.Name, &projectID, &projectName); err != nil {
			return nil, err
		}
		if !workspace.ValidID(entry.ID) {
			continue
		}
		if len(result) == 0 || result[len(result)-1].ID != entry.ID {
			entry.Projects = []workspace.Project{}
			result = append(result, entry)
		}
		if projectID.Valid {
			current := &result[len(result)-1]
			current.Projects = append(current.Projects, workspace.Project{ID: projectID.String, Name: projectName.String})
		}
	}
	return result, rows.Err()
}
