package httpapi

import "net/http"

func (s *server) ListWorkspaces(w http.ResponseWriter, r *http.Request) {
	if !s.guard(w, r) {
		return
	}
	if s.options.Workspaces == nil {
		writeError(w, r, http.StatusNotFound, "WORKSPACES_NOT_CONFIGURED", "Workspaces are not configured")
		return
	}
	if _, ok := s.trustedOperator(w, r); !ok {
		return
	}
	spaces, err := s.options.Workspaces.Workspaces(r.Context())
	if err != nil {
		writeError(w, r, http.StatusServiceUnavailable, "WORKSPACES_UNAVAILABLE", "Workspace directory unavailable")
		return
	}
	writeJSON(w, http.StatusOK, spaces)
}
