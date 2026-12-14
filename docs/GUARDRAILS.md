# Guardrails (`app/guardrails/` and `app/tools/runner.py`)

RepoIntel enforces deterministic defense-in-depth at input, tool execution, evidence ingestion, and output boundaries.

## 1. Input Guardrails (`app/guardrails/input_guard.py`)
- `screen_input()` rejects empty requests, inputs exceeding `max_query_chars`, and explicit prompt-injection patterns (`ignore previous instructions`, `reveal system prompt`, `bypass guardrails`) before any LLM call.

## 2. Tool Execution Sandbox (`app/tools/runner.py`, `app/tools/sandbox.py`)
All agent tool calls pass through `ToolRunner.run(role, tool_name, args)`:
- **Role allowlist:** Only `retriever` can call the 8 read-only tools; `router`, `planner`, `analyst`, and `verifier` have empty allowlists.
- **Path sandbox:** Resolves paths strictly against `repo_root`, rejecting `../` traversal, absolute paths, `.repointel/` internal files, and symlinks escaping `repo_root`.
- **Sensitive-file blocking:** Reuses `app/repository/safeguards.py` to block `.env*`, keys, certificates, binaries, and secret literals.
- **Line-boundary caps & loop detection:** Caps tool output at `tool_max_lines` and `tool_max_tokens` on line boundaries, enforces `max_tool_calls` and `max_run_seconds`, and blocks repeated identical `(tool, args)` calls.

## 3. Indirect Prompt Injection Screening (`app/guardrails/evidence_guard.py`)
- `screen_evidence_for_injections()` scans retrieved snippets for instruction-like directives hidden in comments or docs, flagging them in `RunState.injection_flags` and `guardrail` spans without silently deleting evidence.

## 4. Output Grounding & Redaction (`app/guardrails/output_guard.py`)
- `check_grounding()` deterministically verifies that every `[Ek]` ID exists in `state.evidence`, every `file:start-end` span exists on disk within file bounds, and substantive claims carry citations. Uncited or invalid citations trigger a Verifier failure and Analyst retry.
- `sanitize_final_output()` redacts any private key or API token patterns before returning text to the caller.
