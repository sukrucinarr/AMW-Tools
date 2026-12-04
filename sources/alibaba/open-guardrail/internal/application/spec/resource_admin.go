package spec

import "strings"

type ResourceType string

const (
	ResourcePlatform  ResourceType = "platform"
	ResourceWorkspace ResourceType = "workspace"
	ResourceProject   ResourceType = "project"
	ResourceScene     ResourceType = "scene"
	ResourcePolicy    ResourceType = "policy"
)

type Target struct {
	ResourceType ResourceType
	ResourceID   string
}

func (t ResourceType) Valid() bool {
	switch t {
	case ResourcePlatform, ResourceWorkspace, ResourceProject, ResourceScene, ResourcePolicy:
		return true
	}
	return false
}

func (t Target) Valid() bool {
	if t.ResourceID == "" || len(t.ResourceID) > 255 {
		return false
	}
	switch t.ResourceType {
	case ResourcePlatform:
		return t.ResourceID == "platform"
	case ResourceWorkspace, ResourceProject, ResourcePolicy:
		return true
	case ResourceScene:
		separator := strings.IndexByte(t.ResourceID, ':')
		return separator > 0 && separator < len(t.ResourceID)-1
	default:
		return false
	}
}

func PolicyChain(scope Scope, sceneKey, policyID string) []Target {
	return []Target{{ResourcePlatform, "platform"}, {ResourceWorkspace, scope.WorkspaceID}, {ResourceProject, scope.ProjectID}, {ResourceScene, scope.ProjectID + ":" + sceneKey}, {ResourcePolicy, policyID}}
}

func SceneChain(scope Scope, sceneKey string) []Target {
	return []Target{{ResourcePlatform, "platform"}, {ResourceWorkspace, scope.WorkspaceID}, {ResourceProject, scope.ProjectID}, {ResourceScene, scope.ProjectID + ":" + sceneKey}}
}
