package httpapi

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/alibaba/open-guardrail/internal/adapters/storage"
	runapp "github.com/alibaba/open-guardrail/internal/application/run"
	"github.com/alibaba/open-guardrail/internal/application/spec"
	"github.com/alibaba/open-guardrail/internal/config"
	"github.com/alibaba/open-guardrail/internal/domain/resource"
	rundomain "github.com/alibaba/open-guardrail/internal/domain/run"
)

func TestCallerResourceBindingsAndPrivilegedOverride(t *testing.T) {
	ctx := context.Background()
	store, err := storage.Open(ctx, config.Config{DataDir: t.TempDir(), Database: config.Database{Driver: "sqlite"}})
	if err != nil {
		t.Fatal(err)
	}
	defer store.Close()
	specs := spec.New(store.Specs())
	scope := spec.Scope{WorkspaceID: "default", ProjectID: "default", ActorID: "admin"}
	initial, _, err := specs.InitializeScene(ctx, scope, "recovery", "Recovery", "default", sampleHTTPSpec, "init")
	if err != nil {
		t.Fatal(err)
	}
	p, _, err := specs.CreatePolicy(ctx, scope, "recovery", "bound", "policy")
	if err != nil {
		t.Fatal(err)
	}
	rev, _, err := specs.PublishPolicyRevision(ctx, scope, p.ID, strings.Replace(sampleHTTPSpec, "name: recovery", "name: bound", 1), "publish", false)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := specs.ActivatePolicyRevision(ctx, scope, p.ID, rev.ID, nil); err != nil {
		t.Fatal(err)
	}
	ref := resource.Reference{Kind: "application", ID: "known"}
	if _, err := specs.PutBinding(ctx, scope, "recovery", spec.Binding{Resource: ref, PolicyID: p.ID}); err != nil {
		t.Fatal(err)
	}
	runs := runapp.New(store.Runs())
	handler := New(store, Options{ModelSpecs: specs, ModelRuns: runs, Origin: "https://guardrail.example"})
	call := func(key, token string, body map[string]any) *httptest.ResponseRecorder {
		t.Helper()
		data, _ := json.Marshal(body)
		r := httptest.NewRequest("POST", "https://guardrail.example/runtime/v1alpha1/runs", bytes.NewReader(data))
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set("X-Guardrail-CSRF", "1")
		if token != "" {
			r.Header.Set("Authorization", "Bearer "+token)
		}
		r.Header.Set("Idempotency-Key", strings.ReplaceAll(t.Name(), "/", "-")+"-"+key)
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, r)
		return w
	}
	base := func() map[string]any {
		return map[string]any{"sceneKey": "recovery", "changeSet": map[string]string{"changeSetRef": "example"}}
	}
	expectPolicy := func(w *httptest.ResponseRecorder, policy string) {
		t.Helper()
		var created struct {
			Run map[string]json.RawMessage `json:"run"`
		}
		if w.Code != 201 || json.Unmarshal(w.Body.Bytes(), &created) != nil {
			t.Fatalf("selection: %d %s", w.Code, w.Body.String())
		}
		var selectedPolicy string
		_, hasSelection := created.Run["selection"]
		if json.Unmarshal(created.Run["policyId"], &selectedPolicy) != nil || selectedPolicy != policy || hasSelection != (policy == p.ID) {
			t.Fatalf("selection: %d %s", w.Code, w.Body.String())
		}
	}
	body := base()
	body["policySelection"] = map[string]any{"resources": []resource.Reference{ref}}
	expectPolicy(call("bound", "", body), p.ID)
	expectPolicy(call("omitted", "", base()), initial.Policy.ID)
	body["policySelection"] = map[string]any{"resources": []resource.Reference{{Kind: "application", ID: "unbound"}}}
	expectPolicy(call("unbound", "", body), initial.Policy.ID)

	// Legal ChangeSet and reference limits must also fit the HTTP envelope.
	refs := make([]resource.Reference, resource.MaxResources)
	for i := range refs {
		refs[i] = resource.Reference{Kind: strings.Repeat("a", 64), ID: fmt.Sprintf("%03d", i) + strings.Repeat("&", 125)}
	}
	body = base()
	body["changeSet"] = map[string]string{"payload": strings.Repeat("x", 250<<10)}
	body["policySelection"] = map[string]any{"resources": refs}
	expectPolicy(call("large-context", "", body), initial.Policy.ID)
	body["changeSet"] = map[string]string{"payload": strings.Repeat("x", rundomain.MaxChangeSetBytes)}
	if w := call("oversized-context", "", body); w.Code != 400 {
		t.Fatalf("oversized ChangeSet accepted: %d", w.Code)
	}

	for _, refs := range [][]resource.Reference{{ref, ref}, {{Kind: "Invalid", ID: "x"}}} {
		body = base()
		body["policySelection"] = map[string]any{"resources": refs}
		if w := call("invalid-resources", "", body); w.Code != 400 {
			t.Fatalf("invalid resources accepted: %d", w.Code)
		}
	}
	body = base()
	body["policySelection"] = map[string]string{"revisionId": initial.Revision.ID}

	expectPolicy(call("trusted-override", "", body), initial.Policy.ID)
	body["policySelection"] = map[string]any{"revisionId": initial.Revision.ID, "resources": []resource.Reference{ref}}
	if w := call("mixed-selection", "", body); w.Code != 400 {
		t.Fatalf("resource and explicit selection combined: %d", w.Code)
	}
	body = base()
	body["resources"] = []resource.Reference{ref}
	if w := call("removed-top-level-resources", "", body); w.Code != 400 {
		t.Fatalf("removed top-level resources accepted: %d", w.Code)
	}
	body = base()
	body["policyRevisionRef"] = map[string]string{"policyRevisionId": initial.Revision.ID}
	if w := call("removed-top-level-revision", "", body); w.Code != 400 {
		t.Fatalf("removed top-level revision accepted: %d", w.Code)
	}
	body = base()
	body["references"] = []map[string]string{{"kind": "repo", "id": "org/payment", "displayName": "removed"}}
	if w := call("removed-reference-display-name", "", body); w.Code != 400 {
		t.Fatalf("removed reference displayName accepted: %d", w.Code)
	}
	body = base()
	body["references"] = []map[string]string{{"kind": "repo", "id": "org/payment", "uri": "https://example.com/repo"}}
	if w := call("removed-reference-uri", "", body); w.Code != 400 {
		t.Fatalf("removed reference uri accepted: %d", w.Code)
	}
	body = base()
	body["references"] = []map[string]string{{"kind": "repo", "id": "org/payment"}, {"kind": "app", "id": "payment"}}
	first := call("references-replay", "", body)
	if first.Code != 201 {
		t.Fatalf("create with references: %d %s", first.Code, first.Body.String())
	}
	body["references"] = []map[string]string{{"kind": "app", "id": "payment"}, {"kind": "repo", "id": "org/payment"}}
	second := call("references-replay", "", body)
	if second.Code != 200 {
		t.Fatalf("unordered replay: %d %s", second.Code, second.Body.String())
	}
	var replayed struct {
		References []resource.RunReference `json:"references"`
	}
	if json.Unmarshal(second.Body.Bytes(), &replayed) != nil || len(replayed.References) != 2 || replayed.References[0].Kind != "app" {
		t.Fatalf("replayed references: %s", second.Body.String())
	}
	body["references"] = []map[string]string{{"kind": "app", "id": "payment"}}
	if w := call("references-replay", "", body); w.Code != 409 {
		t.Fatalf("changed references replay: %d", w.Code)
	}
	body = base()
	body["references"] = []map[string]string{{"kind": "app", "id": "payment"}, {"kind": "app", "id": "payment"}}
	if w := call("duplicate-references", "", body); w.Code != 400 {
		t.Fatalf("duplicate references: %d", w.Code)
	}
}
