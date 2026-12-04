package httpapi

import (
	"bytes"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestWorkspacePathRejectsAmbiguousOrUnconfiguredScope(t *testing.T) {
	handler := New(checker{})
	for _, test := range []struct {
		path, header string
		status       int
	}{
		{"/api/v1alpha1/scenes", "open", 400},
		{"/api/v1alpha1/workspaces/default/scenes", "default", 400},
		{"/api/v1alpha1/workspaces/open/scenes", "", 403},
		{"/runtime/v1alpha1/workspaces/open/runs", "", 403},
		{"/api/v1alpha1/workspaces/%6fpen/scenes", "", 400},
		{"/api/v1alpha1/workspaces/open%2Fdefault/scenes", "", 400},
		{"/api/v1alpha1/workspaces/open/", "", 400},
		{"/api/v1alpha1/workspaces/default/scenes?projectId=", "", 400},
		{"/api/v1alpha1/workspaces/default/scenes?projectId=default&projectId=other", "", 400},
		{"/api/v1alpha1/workspaces/default/scenes?projectId=%zz", "", 400},
		{"/api/v1alpha1/workspaces/default/scenes?projectId=other", "", 403},
		{"/api/v1alpha1/workspaces/default/scenes", "", 404},
		{"/api/v1alpha1/workspaces/default/workspaces", "", 404},
		{"/api/v1alpha1/workspaces/default/capabilities", "", 404},
		{"/api/v1alpha1/workspaces/default/audit-events", "", 404},
		{"/runtime/v1alpha1/workspaces/default/scenes", "", 404},
		{"/api/v1alpha1/scenes", "", 404},
	} {
		t.Run(test.path+test.header, func(t *testing.T) {
			request := httptest.NewRequest("GET", test.path, nil)
			if test.header != "" {
				request.Header.Set("X-Workspace-ID", test.header)
			}
			out := httptest.NewRecorder()
			handler.ServeHTTP(out, request)
			if out.Code != test.status {
				t.Fatalf("got %d want %d: %s", out.Code, test.status, out.Body.String())
			}
		})
	}
}

func TestWorkspacePathPreservesOriginalURLAndScopedPattern(t *testing.T) {
	var logs bytes.Buffer
	logger := slog.New(slog.NewTextHandler(&logs, nil))
	s := &server{}
	inner := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if got := requestWorkspaceScope(r); got != (workspaceScope{workspaceID: "default", projectID: "default"}) {
			t.Errorf("scope = %+v, want default workspace and project", got)
		}
		if r.URL.Path != "/api/v1alpha1/scenes/demo" {
			t.Errorf("rewritten path = %q, want /api/v1alpha1/scenes/demo", r.URL.Path)
		}
		r.Pattern = "GET /api/v1alpha1/scenes/{key}"
		w.WriteHeader(http.StatusOK)
	})
	handler := withAccessLog(logger, s.withWorkspacePath(inner))
	req := httptest.NewRequest(http.MethodGet, "/api/v1alpha1/workspaces/default/scenes/demo", nil)
	out := httptest.NewRecorder()
	handler.ServeHTTP(out, req)
	if out.Code != http.StatusOK {
		t.Fatalf("got %d want 200", out.Code)
	}
	if req.URL.Path != "/api/v1alpha1/workspaces/default/scenes/demo" {
		t.Fatalf("original request path mutated: %q", req.URL.Path)
	}
	wantRoute := `route="GET /api/v1alpha1/workspaces/{workspaceId}/scenes/{key}"`
	if !strings.Contains(logs.String(), wantRoute) {
		t.Fatalf("access log missing %s: %s", wantRoute, logs.String())
	}
}
