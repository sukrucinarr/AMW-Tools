# Workspace-scoped management

Workspaces group Scenes, Policies, bindings and Runs. Existing deployments
use the `default` workspace and project for unscoped resources.

## Register a workspace

In trusted-operator deployments, register a workspace and associate projects
with it through the workspace's numeric ID. Each project has its own
business ID. The next request reads the new registration.

## API

`GET /api/v1alpha1/workspaces` lists registered workspaces and their projects.
A workspace with no projects has an empty `projects` array.
Select a workspace in the resource URL:

- Management: `/api/v1alpha1/workspaces/{workspaceId}/scenes`,
  `/policies/{policyId}`, `/runs/{runId}` and their child resources.
- Runtime: `/runtime/v1alpha1/workspaces/{workspaceId}/runs` and its child
  resources.

Use `?projectId={projectId}` on these URLs to select a project in the workspace.
An unregistered workspace or project returns `404 WORKSPACE_NOT_FOUND`. When
omitting the parameter, a named workspace uses its sole project or returns
`409 WORKSPACE_PROJECT_REQUIRED` if it has multiple projects. Unscoped URLs and
`/workspaces/default/...` without a project selection use the original default
workspace and project.

A Submission credential stays bound to its Run, workspace and project. When a
submission URL names a workspace and omits the project, the credential supplies
the Run's project. Trusted operators use the existing authenticated gateway.

## Audit events

`GET /api/v1alpha1/audit-events` is available in standalone deployments and
queries the `default` workspace and project. In trusted-operator deployments,
OpenGuardrail stores each audit event under the workspace and project of the
operation that generated it. Deployment operators inspect the records through
their existing storage access. The audit query API is disabled in this mode,
including for the `default` workspace.

Workspace-prefixed URLs select the scope of Scene, Policy, binding and Run
operations. Audit inspection is outside that routing scope, so
`GET /api/v1alpha1/workspaces/{workspaceId}/audit-events` returns `404`.
