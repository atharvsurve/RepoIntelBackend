# Production Deployment Guide

## 1. Prerequisites
- Managed PostgreSQL (Supabase Pro or RDS) with `infra/supabase/migrations/0001_initial_rls.sql` applied.
- Managed Redis (`REDIS_URL`) for multi-instance job queuing.
- Private S3-compatible object storage (`REPOINTEL_OBJECT_STORE_BACKEND=s3`) for repository archives and `.repointel` snapshots.
- Separate `repointel-api` web replicas (`REPOINTEL_EMBEDDED_WORKER=false`) and dedicated `python -m app.worker` containers (`>=2GB RAM`).

## 2. Mandatory Security Checklist
- `REPOINTEL_ENV=prod`
- `REPOINTEL_AUTH_DISABLED=false`
- `REPOINTEL_ALLOW_LOCAL_PATHS=false`
- Explicit `REPOINTEL_CORS_ORIGINS` (never `*` with credentials)
- `SUPABASE_SERVICE_ROLE_KEY` and LLM keys stored strictly in backend secret manager
- CI/CD gated by `.github/workflows/ci.yml` before `.github/workflows/deploy.yml`
