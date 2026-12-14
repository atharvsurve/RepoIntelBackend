# Frontend Contract (`docs/api/FRONTEND_CONTRACT.md`)

## 1. Authentication & SSE Note

All `/api/v1/*` endpoints (except `/health/live` and `/health/ready`) require `Authorization: Bearer <api_key>` (unless `REPOINTEL_AUTH_DISABLED=true` in `ENV=dev`).

> **Important for SSE:** Browser `EventSource` **cannot** send custom `Authorization` headers, and RepoIntel never accepts API keys in query strings. The frontend MUST read `/api/v1/runs/{run_id}/events` using `fetch()` with a `ReadableStream` reader and pass `Last-Event-ID` on reconnect.

```ts
const res = await fetch(`/api/v1/runs/${runId}/events`, {
  headers: {
    Authorization: `Bearer ${apiKey}`,
    ...(lastEventId ? { "Last-Event-ID": lastEventId } : {}),
  },
});
const reader = res.body!.getReader();
const decoder = new TextDecoder();
// Parse `id:`, `event:`, `data:` frames; stop on `run.completed` / `run.failed` / `run.cancelled`.
```

---

## 2. Core Frontend Flows

1. **Add Repository & Poll to Ready:**
   - `POST /api/v1/repositories` (Git URL) or `POST /api/v1/repositories/upload` (multipart ZIP) → `202 Accepted` with `id` and `job_id`.
   - Poll `GET /api/v1/jobs/{job_id}` for `progress` (`0..100`) and `stage`, or `GET /api/v1/repositories/{id}` until `status === "ready"` (or `"failed"`).
2. **Browse & Search:**
   - `GET /api/v1/repositories/{id}/files`, `/files/content?path=...`, `/map`, `/symbols`, `/graph?file_prefix=...`.
   - `POST /api/v1/repositories/{id}/search` and `POST /api/v1/repositories/{id}/context`.
3. **Start Run & Stream Live:**
   - `POST /api/v1/repositories/{id}/runs` (with optional `Idempotency-Key`) → `202 Accepted` with `run_id`.
   - Open `fetch()` stream on `GET /api/v1/runs/{run_id}/events`.
   - On terminal event, fetch `GET /api/v1/runs/{run_id}`, `/evidence`, and `/trace`.
4. **Error Handling (RFC 9457 `application/problem+json`):**
   - Every error returns `{ type, title, status, detail, code, request_id, errors }`. Display `detail` and log `request_id` for debugging; handle `429` using `Retry-After`.
5. **Resume After Page Refresh:**
   - Persist active `run_id` in URL/sessionStorage. On reload, fetch `GET /api/v1/runs/{run_id}`; if still running, reconnect `/events` with the last seen `seq` in `Last-Event-ID`. If crashed mid-LangGraph run, `POST /api/v1/runs/{run_id}/resume`.

---

## 3. Example Requests (PowerShell & curl)

```powershell
# Create API key
.venv\Scripts\python.exe -m app.main api-key create --name web --scopes read,write

# Add repo by Git URL (PowerShell)
$hdr = @{ Authorization = "Bearer $key"; "Idempotency-Key" = "repo-1" }
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/repositories" -Method Post -Headers $hdr -ContentType "application/json" -Body '{"url":"https://github.com/org/repo.git"}'
```

```bash
# Start ask run (curl)
curl -X POST http://127.0.0.1:8000/api/v1/repositories/$REPO_ID/runs \
  -H "Authorization: Bearer $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"task_type":"ask","query":"How does auth work?","mode":"multiagent","engine":"langgraph"}'
```

---

## 4. Generating a TypeScript Client

The committed OpenAPI 3.1 schema lives at [openapi.json](openapi.json):
```bash
npx openapi-typescript docs/api/openapi.json -o src/api/schema.d.ts
```
