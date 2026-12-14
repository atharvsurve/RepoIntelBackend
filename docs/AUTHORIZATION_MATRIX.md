# RepoIntel — Role-Based Access Control (RBAC) & Authorization Matrix

All permissions are enforced centrally by `AuthorizationService.require_permission(principal, workspace_id, permission)` (`app/services/authorization.py`).

## Roles
- **OWNER:** Full workspace lifecycle control, member/role management, billing/settings, all repository and investigation operations.
- **ADMIN:** Manage repositories, manage non-owner members, run investigations/reviews, view audit logs and reports.
- **DEVELOPER:** Read/index/search permitted repositories, run investigations and code reviews, view evidence and traces.
- **VIEWER:** Read-only access to repositories, files, maps, graphs, investigations, and reports.

## Permission Matrix

| Permission | OWNER | ADMIN | DEVELOPER | VIEWER | Enforced Endpoints / Operations |
|---|:---:|:---:|:---:|:---:|---|
| `workspace:read` | Yes | Yes | Yes | Yes | `GET /workspaces/{id}`, `GET /workspaces/{id}/members` |
| `workspace:update` | Yes | Yes | No | No | `PATCH /workspaces/{id}` |
| `workspace:delete` | Yes | No | No | No | `DELETE /workspaces/{id}` |
| `member:manage` | Yes | Yes* | No | No | `POST/PATCH/DELETE /workspaces/{id}/members` (*ADMIN cannot assign/remove OWNER) |
| `audit:read` | Yes | Yes | No | No | `GET /workspaces/{id}/audit-logs` |
| `repository:read` | Yes | Yes | Yes | Yes | `GET /repositories*`, `/files*`, `/map`, `/symbols*`, `/graph`, `POST /search`, `POST /context` |
| `repository:write` | Yes | Yes | Yes | No | `POST /repositories`, `POST /repositories/upload`, `POST /repositories/{id}/reindex` |
| `repository:delete` | Yes | Yes | No | No | `DELETE /repositories/{id}` |
| `investigation:read` | Yes | Yes | Yes | Yes | `GET /runs*`, `/events`, `/evidence`, `/trace` |
| `investigation:run` | Yes | Yes | Yes | No | `POST /repositories/{id}/runs`, `POST /runs/{id}/cancel`, `POST /runs/{id}/resume` |
| `job:read` | Yes | Yes | Yes | Yes | `GET /jobs*` |
| `job:cancel` | Yes | Yes | Yes | No | `POST /jobs/{id}/cancel` |
| `eval:admin` | Global Admin Scope (`admin`) only | — | — | — | `POST/GET /evals/*`, `GET /metrics` |

## Resource-Level Ownership (IDOR Prevention)
- Every `repository` and `run` belongs to a `workspace_id` (and `owner_id` for legacy API-key backward compatibility).
- Accessing `/repositories/{id}/*` or `/runs/{id}/*` resolves the resource's `workspace_id` from the database and verifies `principal` membership + permission in that workspace (never trusting client-supplied `workspace_id` headers/params alone).
- Cross-workspace access always fails with `403 Forbidden` (`forbidden`).
