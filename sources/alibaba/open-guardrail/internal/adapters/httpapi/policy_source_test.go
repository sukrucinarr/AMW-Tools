package httpapi

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/alibaba/open-guardrail/internal/adapters/storage"
	"github.com/alibaba/open-guardrail/internal/application/spec"
	"github.com/alibaba/open-guardrail/internal/config"
)

func TestPolicySourceIsOpaqueAndExternallySupplied(t *testing.T) {
	ctx := context.Background()
	store, err := storage.Open(ctx, config.Config{DataDir: t.TempDir(), Database: config.Database{Driver: "sqlite"}})
	if err != nil {
		t.Fatal(err)
	}
	defer store.Close()
	handler := New(store, Options{ModelSpecs: spec.New(store.Specs()), Origin: "https://guardrail.example"})
	call := func(method, path, key string, body any, want int) map[string]any {
		t.Helper()
		data, _ := json.Marshal(body)
		req := httptest.NewRequest(method, "https://guardrail.example"+path, bytes.NewReader(data))
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("X-Guardrail-CSRF", "1")
		if key != "" {
			req.Header.Set("Idempotency-Key", key)
		}
		out := httptest.NewRecorder()
		handler.ServeHTTP(out, req)
		if out.Code != want {
			t.Fatalf("%s %s: %d want %d: %s", method, path, out.Code, want, out.Body)
		}
		result := map[string]any{}
		if err := json.Unmarshal(out.Body.Bytes(), &result); err != nil {
			t.Fatal(err)
		}
		return result
	}
	call(http.MethodPost, "/api/v1alpha1/scenes/recovery:initialize", "init", map[string]any{"name": "Recovery", "defaultPolicyName": "default", "yaml": sampleHTTPSpec}, http.StatusCreated)
	path := "/api/v1alpha1/scenes/recovery/policies"
	created := call(http.MethodPost, path, "create", map[string]any{"name": "external", "sourceKey": "repository:A", "sourceJson": "{not parsed}"}, http.StatusCreated)
	id, _ := created["id"].(string)
	if id == "" || created["sourceKey"] != "repository:A" || created["sourceJson"] != "{not parsed}" {
		t.Fatalf("source changed on create: %+v", created)
	}
	if got := call(http.MethodPost, path, "create", map[string]any{"name": "external", "sourceKey": "repository:A", "sourceJson": "{not parsed}"}, http.StatusOK); got["id"] != id {
		t.Fatalf("retry created another Policy: %+v", got)
	}
	if got := call(http.MethodPost, path, "another", map[string]any{"name": "another", "sourceKey": "repository:A", "sourceJson": "{not parsed}"}, http.StatusCreated); got["id"] == id {
		t.Fatalf("source fields unexpectedly became an identity: %+v", got)
	}
	maxUnicodeSource := strings.Repeat("😀", 1024)
	if got := call(http.MethodPost, path, "unicode", map[string]any{"name": "unicode", "sourceJson": maxUnicodeSource}, http.StatusCreated); got["sourceJson"] != maxUnicodeSource {
		t.Fatalf("create truncated maximum-length Unicode source: %+v", got)
	}
	call(http.MethodPost, path, "create", map[string]any{"name": "external", "sourceKey": "repository:B", "sourceJson": "{not parsed}"}, http.StatusConflict)
	policyPath := "/api/v1alpha1/policies/" + id
	if got := call(http.MethodGet, policyPath, "", nil, http.StatusOK); got["sourceKey"] != "repository:A" {
		t.Fatalf("read lost source: %+v", got)
	}
	if got := call(http.MethodPut, policyPath+"/source", "", map[string]any{"sourceJson": maxUnicodeSource}, http.StatusOK); got["sourceJson"] != maxUnicodeSource {
		t.Fatalf("update truncated maximum-length Unicode source: %+v", got)
	}
	if got := call(http.MethodPut, policyPath+"/source", "", map[string]any{"sourceKey": "new", "sourceJson": "opaque text"}, http.StatusOK); got["sourceKey"] != "new" || got["sourceJson"] != "opaque text" {
		t.Fatalf("update lost source: %+v", got)
	}
	workspacePath := "/api/v1alpha1/workspaces/default/policies/" + id
	if got := call(http.MethodPut, workspacePath+"/source", "", map[string]any{"sourceKey": "workspace", "sourceJson": "still opaque"}, http.StatusOK); got["sourceKey"] != "workspace" {
		t.Fatalf("workspace path lost source: %+v", got)
	}
	call(http.MethodPut, policyPath+"/source", "", map[string]any{"sourceKey": strings.Repeat("界", 65)}, http.StatusBadRequest)
	call(http.MethodPut, policyPath+"/source", "", map[string]any{"sourceJson": strings.Repeat("x", 1025)}, http.StatusBadRequest)
	if got := call(http.MethodGet, policyPath, "", nil, http.StatusOK); got["sourceKey"] != "workspace" {
		t.Fatalf("invalid update changed source: %+v", got)
	}
	call(http.MethodPut, policyPath+"/source", "", map[string]any{}, http.StatusOK)
	if got := call(http.MethodGet, policyPath, "", nil, http.StatusOK); got["sourceKey"] != nil || got["sourceJson"] != nil {
		t.Fatalf("clear retained source: %+v", got)
	}
}
