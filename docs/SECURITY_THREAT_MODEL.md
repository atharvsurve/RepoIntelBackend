# RepoIntel — Security Threat Model

## 1. Assets Protected
1. Private customer source code (uploaded ZIPs, cloned Git repositories, `index.db`, `vectors.faiss`).
2. Authentication credentials (Supabase JWTs, `ri_...` API keys, GitHub OAuth/PAT tokens, LLM API keys).
3. Investigation outputs, evidence snippets, traces, and audit logs.

## 2. Threat Analysis & Mitigations

| Threat Category | Attack Vector | Mitigation in RepoIntel | Code / Config Location |
|---|---|---|---|
| **Spoofing / Auth Bypass** | Forged, expired, `alg=none`, or wrong-audience JWT | Independent signature, `exp`, `iss`, `aud`, and `sub` verification via PyJWT + Supabase JWKS / HMAC secret; never trust body/query `user_id` | `app/infra/jwt_auth.py`, `app/api/deps.py` |
| **Broken Access Control / IDOR** | User A guesses `repository_id`, `run_id`, `job_id`, or `workspace_id` belonging to Workspace B | Every service call resolves `workspace_id` from DB and invokes `AuthorizationService.require_permission(principal, workspace_id, perm)` | `app/services/authorization.py`, `app/services/*` |
| **RLS Bypass via Service Role** | Backend uses Supabase service-role key which bypasses PostgreSQL RLS | Equivalent RBAC + tenant-scoping enforced unconditionally in backend `AuthorizationService`; RLS acts as defense-in-depth for direct/client DB access | `infra/supabase/migrations/0001_initial_rls.sql`, `app/services/authorization.py` |
| **ZIP Ingestion Attacks** | Zip slip (`../../etc/passwd`), zip bombs, symlinks, oversized uploads, `.env` secrets | `archive.py` rejects `..`, absolute paths, symlinks, excessive compression ratios, max file count/bytes; `safeguards.py` skips `.env`/keys; body size limit middleware | `app/infra/archive.py`, `app/repository/safeguards.py`, `app/api/middleware.py` |
| **SSRF via Git URL** | `file://`, `ssh://`, `http://169.254.169.254`, DNS rebinding to private IPs, credential-in-URL | `SafeGitClient` enforces `https://` only, optional `git_allowed_hosts`, resolves DNS and blocks private/loopback/link-local/metadata IPs, passes tokens via env only | `app/infra/git_client.py` |
| **Prompt Injection (Direct & Indirect)** | Malicious instructions in user query or repo comments/Markdown; Unicode homoglyphs; unclosed-fence grounding bypass; Markdown image exfil | NFKC + zero-width normalization, delimiter-escape blocking, `<repo_data>` untrusted delimiters, paired-fence `check_grounding()`, Markdown image neutralization, secret redaction | `app/guardrails/input_guard.py`, `evidence_guard.py`, `output_guard.py` |
| **Tool & Agent Abuse** | Shell execution, filesystem escape, infinite loops, budget exhaustion | Read-only `ToolRunner` allowlist, `resolve_sandboxed_file()`, loop detection, token/step/tool/cost budgets, per-key/workspace quotas | `app/tools/sandbox.py`, `app/agents/graph/` |
| **DoS / Resource Exhaustion** | Flood of ingestion or LLM runs | Token-bucket `RateLimiter` (`429 + Retry-After`), per-key/workspace concurrent & daily quotas, `max_request_body_bytes` | `app/infra/rate_limit.py`, `app/services/run_service.py` |
| **Log / Error Secret Leakage** | Stack traces, Bearer tokens, or `.env` secrets in HTTP responses or logs | RFC 9457 `problem+json` hides tracebacks; `redact_sensitive_text()` applied to access logs and outputs; `GIT_TERMINAL_PROMPT=0` | `app/api/errors.py`, `app/api/middleware.py` |
