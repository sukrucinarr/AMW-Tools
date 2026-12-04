// Package workspace defines the storage-backed workspace directory.
package workspace

import (
	"context"
	"errors"
	"regexp"
)

var ErrNotFound = errors.New("workspace or project not found")
var ErrProjectRequired = errors.New("workspace has multiple projects")
var identifier = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$`)

func ValidID(id string) bool { return identifier.MatchString(id) }

type Entry struct {
	ID       string    `json:"workspaceId"`
	Name     string    `json:"displayName"`
	Projects []Project `json:"projects"`
}

type Project struct {
	ID   string `json:"projectId"`
	Name string `json:"displayName"`
}

type Repository interface {
	WorkspaceProject(ctx context.Context, workspaceID, projectID string) (string, error)
	Workspaces(ctx context.Context) ([]Entry, error)
}
