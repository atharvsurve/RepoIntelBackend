# RepoIntel — Deployment & Multi-Tenant SaaS Architecture

## 1. Existing Codebase Baseline (Verified)
- **Runtime:** Python 3.11+ (`pyproject.toml`), FastAPI (`0.167.0`), Uvicorn (`0.56.0`), Pydantic v2, LangGraph (`1.2.25`) + `langgraph-checkpoint-sqlite`, Tree-sitter (`python`, `java`), FastEmbed (`BAAI/bge-small-en-v1.5`), FAISS, Pinecone, NetworkX.
- **Engine (`app/repository/`, `app/parser/`, `app/chunking/`, `app/embeddings/`, `app/storage/`, `app/retrieval/`, `app/graph/`, `app/context/`):** Synchronous, LLM-free indexing and retrieval engine. Each repository workspace stores `source/`, `index.db` (SQLite + FTS5), `faiss/vectors.faiss`, and checkpoints under `REPOINTEL_STORAGE_ROOT/workspaces/{repository_id}/` (`app/infra/storage.py`).
- **API & Infra (`app/api/`, `app/services/`, `app/infra/`):** FastAPI `/api/v1` with RFC 9457 `problem+json` error handling, Bearer API-key authentication (`app/infra/api_keys.py`), SQLite `AppDatabase` (`app/infra/db.py`, `v001_initial.sql`), SQLite `jobs` queue + `app/worker.py`, SSE event streaming (`app/infra/events.py`), `SafeGitClient` (`app/infra/git_client.py`), and `archive.py` ZIP protection.
- **Frontend (`frontend/`):** React + TypeScript + Vite + Tailwind CSS v4 + React Flow + Recharts + Framer Motion.

## 2. Target Multi-Tenant SaaS Architecture

```
Browser (Vercel Free / CDN)
  ├── Supabase Auth (Email/Password, Google OAuth, JWT + Refresh)
  └── React SPA (frontend/) ──HTTPS + Bearer JWT──▶ FastAPI API (Render / Container)
                                                        ├── JWT/JWKS Verifier + API Key Auth
                                                        ├── Central RBAC (AuthorizationService)
                                                        ├── Rate Limiter + Security Headers
                                                        ├── Audit Logger (append-only)
                                                        │
                                   ┌────────────────────┼────────────────────┐
                                   ▼                    ▼                    ▼
                          Supabase Postgres       Redis Job Queue     Private Object Store
                       (Metadata + RLS + Audit)   (Queue / Broker)    (ZIPs, Artifacts, Snapshots)
                                                        │
                                                        ▼
                                             Background Worker (app/worker.py)
                                               ├── Existing RepoIntel Engine
                                               ├── Per-Tenant Isolated Workspace
                                               └── LangGraph Multi-Agent Pipeline
```

## 3. Storage & Index Isolation Strategy
- **Local / Dev Mode:** `AppDatabase` (SQLite with `v002_workspaces_rbac_audit.sql`) + `WorkspaceStorage` (`data/workspaces/{repository_id}/`) + `SQLiteJobQueue`. Zero external services required.
- **Cloud / SaaS Mode:**
  - **Application Metadata & Audit Logs:** Supabase PostgreSQL (`infra/supabase/migrations/0001_initial_rls.sql`) with Row Level Security (RLS).
  - **Repository Archives & Index Snapshots:** Private object storage via `ObjectStore` Protocol (`app/infra/object_store.py`) so container restarts on Render do not lose uploaded ZIPs or `.repointel` index snapshots.
  - **Vector Isolation:** FAISS indices are isolated per `repository_id` directory (never shared across tenants); Pinecone (when enabled with `REPOINTEL_ALLOW_CLOUD=true`) isolates by `repointel-{workspace_id}-{repository_id}` namespace and wipes on delete.
  - **Cache Keys:** LLM and embedding caches include `(tenant/workspace_id, repository_id, model_name)` scope.

## 4. Hosting & Free-Tier Reality Check
- **Vercel (Frontend):** Free tier supports static React/Vite SPA with HTTPS and custom domains; no server-side secrets stored.
- **Supabase (Auth + Postgres + Storage):** Free tier includes 50k MAU auth, 500MB Postgres, 1GB storage. **Limitation:** Free projects pause after 7 days of inactivity.
- **Render (Backend + Worker):** Free web services spin down after 15 minutes of inactivity (30–60s cold start), have **ephemeral local disk** (requiring external ObjectStore/Postgres), and **512MB RAM** (FastEmbed `BAAI/bge-small-en-v1.5` + FAISS fits tightly; heavy repos or concurrent workers require a paid instance or `EMBEDDING_PROVIDER=hash`/API embeddings).
- **Redis (Upstash / Render):** Required for multi-instance queues; single-instance dev/small deployments can continue using the SQLite `jobs` table (`EMBEDDED_WORKER=true`).
