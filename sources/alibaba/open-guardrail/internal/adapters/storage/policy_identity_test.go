package storage

import (
	"context"
	"strings"
	"testing"

	"github.com/alibaba/open-guardrail/internal/application/spec"
)

func TestPolicyIdentityIndependentOfYAMLName(t *testing.T) {
	for _, backend := range registeredDrivers() {
		t.Run(backend.name, func(t *testing.T) {
			store := identityStore(t, backend.name)
			ctx := context.Background()
			for _, query := range []string{
				"INSERT INTO workspace(workspace_id,name) VALUES('w','w')",
				"INSERT INTO project(project_id,workspace_id,name) VALUES('p',(SELECT id FROM workspace WHERE workspace_id='w'),'p')",
			} {
				if _, err := store.db.ExecContext(ctx, query); err != nil {
					t.Fatal(err)
				}
			}
			scope := spec.Scope{WorkspaceID: "w", ProjectID: "p", ActorID: "admin"}
			repo := spec.New(store.Specs())
			initial, _, err := repo.InitializeScene(ctx, scope, "recovery", "Recovery", "default", sampleSpec, "init")
			if err != nil {
				t.Fatal(err)
			}
			other, created, err := repo.CreatePolicy(ctx, scope, "recovery", "repository", "create")
			if err != nil || !created || other.ID == initial.Policy.ID {
				t.Fatalf("same YAML name: %+v %v", other, err)
			}
			first, _, err := repo.PublishPolicyRevision(ctx, scope, other.ID, sampleSpec, "first", false)
			if err != nil {
				t.Fatal(err)
			}
			changed := strings.Replace(sampleSpec, "name: recovery", "name: renamed", 1)
			second, _, err := repo.PublishPolicyRevision(ctx, scope, other.ID, changed, "second", false)
			if err != nil || first.ID == second.ID {
				t.Fatalf("renamed revision: %+v %v", second, err)
			}
			if _, err := repo.ActivatePolicyRevision(ctx, scope, other.ID, second.ID, nil); err != nil {
				t.Fatal(err)
			}
			if got, err := repo.GetPolicyRevision(ctx, scope, first.ID); err != nil || got.YAML != sampleSpec {
				t.Fatalf("history changed: %+v %v", got, err)
			}
		})
	}
}
