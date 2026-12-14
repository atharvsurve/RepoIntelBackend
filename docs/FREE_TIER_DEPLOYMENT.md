# Free-Tier Deployment Guide (Vercel + Render + Supabase)

## Stack & Cost
- **Frontend:** Vercel Hobby (Free) — serves `frontend/` static bundle with HTTPS.
- **Auth & PostgreSQL:** Supabase Free — Auth (Email/Password + Google OAuth) + 500MB Postgres with RLS (`infra/supabase/migrations/0001_initial_rls.sql`).
- **Backend API:** Render Free Web Service — runs `Dockerfile` with `REPOINTEL_EMBEDDED_WORKER=true`.

## Critical Free-Tier Limitations (Read Before Deploying)
1. **Render Free Sleeping & Ephemeral Disk:** Free web services spin down after 15 minutes of inactivity (30–60s cold start) and lose local container filesystem on restart/redeploy. Persistent production workloads require mounting a Render Disk or configuring an external `ObjectStore` + Postgres.
2. **Render Free 512MB RAM Limit:** Running `fastembed` (`BAAI/bge-small-en-v1.5`) + FAISS + LangGraph fits near the 512MB ceiling. For larger repositories, set `REPOINTEL_EMBEDDING_PROVIDER=hash` for keyword/structural testing or upgrade to a 1–2GB Starter/Standard instance.
3. **Render Free Background Workers:** Render does not offer a free dedicated background worker tier; `REPOINTEL_EMBEDDED_WORKER=true` runs the worker inside the web process until you upgrade to a paid worker.
4. **Supabase Free Pause Policy:** Free Supabase projects pause after 7 days of inactivity and have no automated daily backups.

## Steps
1. Create a Supabase project, run `infra/supabase/migrations/0001_initial_rls.sql` in SQL Editor, and enable Email + Google OAuth providers.
2. Deploy `repointel-api` on Render using `render.yaml` and set `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, and `REPOINTEL_CORS_ORIGINS`.
3. Deploy `frontend/` on Vercel with `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` (never add `SUPABASE_SERVICE_ROLE_KEY` to Vercel).
