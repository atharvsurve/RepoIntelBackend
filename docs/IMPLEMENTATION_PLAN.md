# RepoIntel — Multi-Tenant SaaS Implementation Plan

## Phase 1: Auth, Workspaces, RBAC & Audit Logging (Backend + SQLite AppDB)
1. Add `pyjwt[crypto]` via `uv` for signature-verified Supabase JWT validation (JWKS RS256/ES256 + HS256 secret fallback, strict `iss`/`aud`/`exp`/`sub` checks).
2. Extend `Principal` (`app/api/deps.py`) with `user_id`, `email`, `auth_type` (`jwt` | `api_key` | `dev`), and keep existing `ri_...` API keys working.
3. Add `app/infra/migrations/v002_workspaces_rbac_audit.sql`: `profiles`, `workspaces`, `workspace_members`, `audit_logs`, plus `workspace_id` on `repositories` and `runs`.
4. Implement `WorkspaceStore` (`app/infra/workspaces_db.py`), `AuditLogStore` (`app/infra/audit_db.py`), and `AuthorizationService` (`app/services/authorization.py`).
5. Add `/api/v1/auth/me` (`app/api/routers/auth.py`) and `/api/v1/workspaces/*` (`app/api/routers/workspaces.py`), and wire workspace RBAC + audit logging into `RepositoryService` and `RunService`.

## Phase 2: PostgreSQL Schema, Alembic/SQL Migrations, RLS & Cloud Seams
1. Add `infra/supabase/migrations/0001_initial_rls.sql` (full PostgreSQL multi-tenant schema with UUIDs, indexes, and RLS policies) + `alembic/` configuration for managed Postgres migrations.
2. Add `app/infra/object_store.py` (`ObjectStore` Protocol + `LocalObjectStore` + `S3ObjectStore` config seam) and `app/infra/queue.py` (`JobQueue` Protocol + `SQLiteJobQueue` + `RedisJobQueue` seam).
3. Add security headers middleware in `app/api/middleware.py`.

## Phase 3: Frontend Auth, Workspaces & Protected Routes
1. Install `@supabase/supabase-js` in `frontend/` and create `frontend/src/lib/supabase.ts`.
2. Add `AuthPage.tsx` (Login, Register, Password Reset, Email Verification notice) and `WorkspacesPage.tsx` (workspace switcher, member invite/role management, audit log viewer).
3. Protect routes in `App.tsx`, hide unauthorized actions based on workspace role, and support both Supabase JWT sessions and local API-key dev mode.

## Phase 4: CI/CD, Deployment Configs & Security Test Suite
1. Add `.github/workflows/ci.yml` (ruff, mypy, pytest, security tests, frontend tsc+build) and `.github/workflows/deploy.yml`.
2. Add `render.yaml`, `frontend/vercel.json`, update `.env.example`, and write `docs/FREE_TIER_DEPLOYMENT.md` and `docs/PRODUCTION_DEPLOYMENT.md`.
3. Add `tests/test_saas_security.py` covering JWT validation (valid/expired/wrong iss/wrong aud/bad sig/missing), RBAC matrix for all 4 roles, cross-workspace IDOR denial, and audit log immutability.
