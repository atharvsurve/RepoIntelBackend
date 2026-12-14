# Chapter 05 — Agents & Orchestration (Q1 Continued)

## 1. Purpose

RepoIntel separates reasoning into five narrow, stateless agent classes (`RouterAgent`, `PlannerAgent`, `RetrieverAgent`, `AnalystAgent`, `VerifierAgent`) that communicate only through a shared Pydantic `RunState` (`app/agents/models.py`). Two orchestration engines drive those exact same five agents: a legacy plain-Python loop (`app/agents/orchestrator.py::run_multiagent`, `--engine legacy`, default) and a compiled LangGraph `StateGraph` (`app/agents/graph/`, `--engine langgraph`). Keeping agent logic separate from orchestration allows swapping control flow, checkpointing, and retry policies without touching prompts or tools.

## 2. Diagram (Compiled LangGraph `StateGraph`, `docs/graph.mmd`)

```mermaid
graph TD
    Start(["__start__"]) --> InGuard["input_guard"]
    InGuard -.->|"guardrail_blocked"| Degrade["degrade"]
    InGuard -.->|"continue"| Router["router"]
    Router -.->|"unsafe / unanswerable / budget"| Degrade
    Router -.->|"continue"| BaseCtx["base_context (no LLM)"]
    BaseCtx --> Planner["planner"]
    Planner -.->|"error / budget"| Degrade
    Planner -.->|"continue"| Prefetch["prefetch"]
    Prefetch --> Retriever["retriever"]
    Retriever -.->|"more steps"| Retriever
    Retriever -.->|"no evidence / error"| Degrade
    Retriever -.->|"analyst"| Analyst["analyst"]
    Analyst -.->|"soft budget"| OutGuard["output_guard"]
    Analyst -.->|"verifier"| Verifier["verifier"]
    Analyst -.->|"error"| Degrade
    Verifier -.->|"fail + retries left"| Analyst
    Verifier -.->|"pass"| OutGuard
    Verifier -.->|"fail twice"| Degrade
    OutGuard --> Finalize["finalize"]
    Degrade --> Finalize
    Finalize --> End(["__end__"])
```

## 3. Walkthrough of the Code

### Shared State & Five Agents

| File | One-Line Job | Key Symbols & Line Refs | What the LLM Sees (Least-Context) |
|---|---|---|---|
| `app/agents/models.py` | Shared Pydantic state and agent I/O schemas | `StopReason`, `EvidenceItem` (`:L31`), `RouterOutput` (`:L47`), `PlanStep`, `PlannerOutput`, `RetrieverAction`, `ReviewFinding`, `AnalystOutput`, `VerifierOutput`, `RunState` | Defines `verification_status` (`VERIFIED`, `PARTIALLY_VERIFIED`, `UNVERIFIED`) |
| `app/agents/router.py` | Classifies task and sets budget (`ask`/`review`/`unanswerable`/`unsafe`) | `RouterAgent.run` (`:L34`) | **Task text only** (`<user_task>`), zero repo code |
| `app/agents/planner.py` | Decomposes query into `sub_questions` and `PlanStep`s | `PlannerAgent.run` (`:L33`) | Task + PageRank `repo_map` (trimmed to `900` tokens in `<repo_data>`) |
| `app/agents/retriever.py` | Bounded read-only tool loop + deterministic sub-question prefetch | `prefetch_sub_questions`, `RetrieverAgent.run` | Pending `PlanStep`s + `[E1..En]` index + scratchpad; blocks duplicate calls |
| `app/agents/analyst.py` | Synthesizes `[Ek]`-cited `answer`, `claims`, and `findings` (`ReviewFinding`) | `AnalystAgent.run` (`:L36`) | Curated `[E1..En]` evidence pack + matched sub-questions (+ verifier feedback on retry) |
| `app/agents/verifier.py` | Combines LLM judge with deterministic checks A–E | `VerifierAgent.run` (`:L37`) | Evidence pack + draft `answer`, `claims`, `findings` (never overrides deterministic failures) |
| `app/agents/evidence.py` | `[Ek]` deduplication, sub-question matching, `<repo_data>` framing, pre-call budget check | `append_deduped_evidence`, `associate_evidence_with_subquestions`, `format_evidence_block`, `run_agent_llm_call` | Checks `total_tokens + est_input + max_output > token_budget` **before** calling LLM |
| `app/agents/baseline.py` | Single-pass control mode (`--mode baseline`) + `degrade_with_context` | `run_baseline`, `degrade_with_context` (`:L45-L73`), `flush_run_metrics` | `degrade_with_context` preserves any non-empty `state.draft` with `verified=False` |

### Context-Engineering Techniques Used
1. **Least-Context Isolation:** Router never sees code; Planner sees only `repo_map`; Verifier sees only draft + evidence.
2. **Untrusted Delimiters:** All repo code is wrapped in `<repo_data label='UNTRUSTED_...'>` (`app/agents/evidence.py`, `app/agents/planner.py:L42-L44`).
3. **Stable `[Ek]` IDs & Overlap Dedup:** `append_deduped_evidence` merges overlapping spans in the same file while preserving sub-question tags.
4. **Pre-Call Budget & Soft Reserve:** `run_agent_llm_call` checks estimated input + `max_output_tokens` before calling the LLM; `RetrieverAgent` reserves `analyst_reserve_ratio` (`0.35`) and skips extra turns at `80%` (`budget_soft_limit_ratio`).
5. **Prompt Versioning:** `load_prompt(name)` (`app/agents/prompts.py`) appends `@<sha256[:12]>` to every prompt version recorded in `RunState.prompt_versions`.

### LangGraph Engine (`app/agents/graph/`) & Legacy Orchestrator

| File | One-Line Job | Key Symbols & Line Refs |
|---|---|---|
| `app/agents/graph/state.py` | `GraphState(RunState)` with reducers | `merge_evidence`, `append_str`, `GraphState` (`:L41`), `to_run_state` (`:L51`) |
| `app/agents/graph/deps.py` | Per-run dependency container | `Deps`, `build_deps` |
| `app/agents/graph/nodes.py` | Thin node wrappers + node-boundary budget check | `_check_node_budget`, `_run_agent_stage`, 11 node functions |
| `app/agents/graph/routing.py` | Pure conditional edges | `route_after_any`, `route_after_retriever`, `route_after_analyst`, `route_after_verifier` |
| `app/agents/graph/build.py` | Compiles `StateGraph`, attaches `RetryPolicy`, exports Mermaid | `is_transient_llm_error`, `default_llm_retry_policy`, `build_multiagent_graph`, `export_graph_mermaid` |
| `app/agents/graph/checkpoint.py` | SQLite checkpointing (`pickle_fallback=False`) & pruning | `open_checkpoint_saver`, `touch_checkpoint_run`, `prune_checkpoints` |
| `app/agents/graph/runner.py` | `run_graph`, `resume_graph`, `stream_mode="updates"` | `format_stream_progress`, `run_graph`, `resume_graph` |
| `app/agents/orchestrator.py` | Legacy plain-Python orchestrator (marked deprecated) | `run_multiagent` (`--engine legacy`, default) |

## 4. Worked Example with Real Values

In `tests/test_langgraph_features.py::test_checkpoint_resume_skips_completed_planner_and_prune`:
1. `run_graph` runs `input_guard` → `router` → `base_context` → `planner` → `prefetch`, then crashes in `retriever` after 3 transient `LLMUnavailable` retries (`RetryPolicy(max_attempts=3)`), saving the checkpoint to `.repointel/checkpoints.db` (`thread_id = run_id`) and returning `stop_reason = StopReason.LLM_UNAVAILABLE`.
2. `resume_graph(repo, crashed.run_id, resume_llm, settings)` loads the checkpointed `GraphState`, **skips** `router`, `base_context`, and `planner`, and resumes directly at `retriever` → `analyst` → `verifier` → `output_guard` → `finalize` (`len(resume_llm.calls) == 3`), finishing with `stop_reason = StopReason.COMPLETED`, `verified = True`.

## 5. Design Decisions & Trade-offs

- **Strangler Migration (`--engine legacy|langgraph`):** Keeping `legacy` as default until `langgraph` passes the parity gate prevents silent latency regressions while letting users opt into checkpointing/resume/streaming immediately (`docs/DECISIONS.md` ADR-021).
- **Pickle Disabled (`JsonPlusSerializer(pickle_fallback=False)`):** Prevents arbitrary code execution when deserializing `.repointel/checkpoints.db` (`app/agents/graph/checkpoint.py:L42-L43`).

## 6. Failure Modes & Stop Reasons

Every run ends with one `StopReason` (`app/agents/models.py:L19-L28`): `completed`, `budget_exceeded`, `max_steps`, `verifier_failed_twice`, `guardrail_blocked`, `llm_unavailable`, or `no_evidence`. Any terminal failure routes to `degrade_node` / `degrade_with_context`, which never discards a completed `draft`.

## 7. Try It Yourself

```powershell
.venv\Scripts\python.exe -m pytest tests\test_langgraph_skeleton.py tests\test_langgraph_features.py -v
```
Output: `8 passed`.

## 8. Where It Is Tested

- `tests/test_agents_and_orchestrator.py` — Legacy orchestrator stop reasons and agent prompts.
- `tests/test_pipeline_fixes.py` — Sub-question association, retriever loop blocking, verifier checks A–E, `ReviewFinding` grounding.
- `tests/test_langgraph_skeleton.py` — Pure routing branches, node partial updates, all 7 `StopReason`s.
- `tests/test_langgraph_features.py` — Transient retry vs `LLMInvalidOutput`, checkpoint/resume/prune, streaming, Mermaid freshness.

## 9. Self-Check

1. Why does `run_agent_llm_call` check token budget *before* calling `llm.complete()` instead of after?
2. Which `LLMError` subclasses trigger LangGraph's `RetryPolicy`, and which do not?
3. What happens if `VerifierAgent` passes `"I could not find this in the repository."` when relevant `[E1]` evidence exists?
