# Chapter 09 — Life of a Request (End-to-End Concrete Trace)

## 1. Purpose

The fastest way to understand RepoIntel is to trace one real query from CLI entry to final output. Below we follow **two** real offline executions on `tests\fixtures\synthetic_booking_repo`:
1. A complete **end-to-end passing baseline run** (`run_eecb071aa909`, `ask --mode baseline --provider cassette`) that produced a verified answer.
2. A real **LangGraph multi-agent trace** (`run_377555e7a22d`, `trace show run_377555e7a22d`) showing exact span nesting, node names, token counts, and `RetryPolicy` behavior.

## 2. Diagram

```mermaid
sequenceDiagram
    participant CLI as app/main.py & cli_agents.py
    participant Guard as screen_input()
    participant Ctx as ContextAssembler
    participant LLM as LLMClient (cassette)
    participant Out as check_grounding() + sanitize_final_output()
    participant Obs as RunTracer (SQLite + JSONL)

    CLI->>Guard: "What statuses can a Booking have in BookingStatus?"
    Guard-->>CLI: InputGuardResult(allowed=True)
    CLI->>Ctx: assemble(repo, query, total_budget=3000)
    Ctx-->>CLI: ContextPackage (15 evidence items [E1..E15])
    CLI->>LLM: complete(AnalystOutput, max_tokens=900)
    LLM-->>CLI: AnalystOutput + TokenUsage(total=3672)
    CLI->>Out: check_grounding(answer, ev_locs)
    Out-->>CLI: GroundingReport(valid=True)
    CLI->>Obs: flush_run_metrics(run_eecb071aa909)
```

## 3. Step-by-Step Walkthrough: Baseline Run (`run_eecb071aa909`)

Command executed (`task-1848`):
```powershell
.venv\Scripts\python.exe -m app.main ask --repo tests\fixtures\synthetic_booking_repo --query "What statuses can a Booking have in BookingStatus?" --mode baseline --provider cassette --cassette evals\cassettes\baseline.json --vector-backend faiss
```

1. **CLI Parsing (`app/main.py::main`):** Parses `--mode baseline --provider cassette --cassette evals\cassettes\baseline.json --vector-backend faiss`, builds `Settings(vector_backend="faiss")`, and calls `handle_ask_or_review()` (`app/cli_agents.py:L60`).
2. **Client Setup (`app/cli_agents.py::build_llm_client`):** Instantiates `RecordReplayClient("evals/cassettes/baseline.json", replay_only=True)` (`app/llm/cassette.py`).
3. **Runner Init (`app/agents/baseline.py::run_baseline`):** Creates `RunTracer(run_id="run_eecb071aa909")` backed by `SQLiteAndJsonlSink` and initializes `RunState`.
4. **Input Guard (`app/guardrails/input_guard.py::screen_input`):** Checks query length (`<= 4000`) and `_INJECTION_PATTERNS` → `InputGuardResult(allowed=True, flags=[])`, recording `guardrail:input` span.
5. **Context Assembly (`app/context/assembler.py::ContextAssembler.assemble`):** Runs `RetrievalEngine.search()` (FTS5 + FAISS + structural → RRF `k=60`), expands dependency graph, packs complete spans (`src/models.py:9-12` as `[E1]`, `src/models.py:15-21` as `[E2]`, `src/booking_service.py:58-66` as `[E3]`, ..., `[E15]`).
6. **Injection Screening (`app/guardrails/evidence_guard.py::screen_evidence_for_injections`):** Scans `[E1..E15]` for instruction patterns (`flags=[]`).
7. **LLM Call (`app/agents/evidence.py::run_agent_llm_call`):** Checks `token_budget` before calling `RecordReplayClient.complete(..., response_model=AnalystOutput)`, recording `llm_call` span (`tokens=3672`, `cost=$0.00000`).
8. **Grounding & Sanitization (`app/guardrails/output_guard.py::check_grounding` & `sanitize_final_output`):** Verifies every `[E1]..[E15]` citation against `tests\fixtures\synthetic_booking_repo` files on disk (`verified=True`).
9. **Metrics & Output (`app/agents/baseline.py::flush_run_metrics`, `app/cli_agents.py::_print_run_output`):** Writes `RunMetrics` to SQLite `run_summaries` and prints the `[E1]`-cited answer plus footer:
   `[run_id=run_eecb071aa909 mode=baseline stop_reason=completed verified=True tokens=3672 (baseline=3672) cost=$0.00000 time=2322.5ms]`

## 4. Step-by-Step Walkthrough: LangGraph Trace (`run_377555e7a22d`)

From `.venv\Scripts\python.exe -m app.main trace show run_377555e7a22d --repo tests\fixtures\synthetic_booking_repo`:
1. **`multiagent_run`** (`run`, `3865.4ms`, `engine=langgraph`) opened in `app/agents/graph/runner.py:L176-L178`.
2. **`guardrail:input_guard`** (`94.8ms`, `tokens=0`) → child `guardrail:input` (`allowed=True`).
3. **`agent:router`** (`64.0ms`, `tokens=268`) → child `llm:router` (`in=253`, `out=15`, `prompt_version=1.0@1abaf50ea398`).
4. **`node:base_context`** (`564.3ms`, `tokens=0`) — runs `ContextAssembler` once without LLM calls.
5. **`agent:planner`** (`68.0ms`, `tokens=838`) → child `llm:planner` (`in=802`, `out=36`, `prompt_version=1.0@e4f843ee569a`).
6. **`node:prefetch`** (`0.8ms`, `tokens=0`) — runs `prefetch_sub_questions`.
7. **`agent:retriever`** (`70.6ms`, `101.3ms`, `104.6ms`) — shows 3 attempts (`RetryPolicy(max_attempts=3)`) on `LLMUnavailable: Cassette miss` before `runner.py` routes to `degrade_with_context`.

## 5. Try It Yourself

```powershell
.venv\Scripts\python.exe -m app.main ask --repo tests\fixtures\synthetic_booking_repo --query "What statuses can a Booking have in BookingStatus?" --mode baseline --provider cassette --cassette evals\cassettes\baseline.json --vector-backend faiss
.venv\Scripts\python.exe -m app.main trace show run_377555e7a22d --repo tests\fixtures\synthetic_booking_repo
```

## 6. Self-Check

1. In `run_377555e7a22d`, why did `node:base_context` use `0` LLM tokens while taking `564.3ms`?
2. Which function verifies `[E1]` and `src/models.py:9-12` against disk after the Analyst responds?
3. Why did `agent:retriever` appear 3 times in `run_377555e7a22d`?
