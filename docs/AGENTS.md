# Multi-Agent Architecture (`app/agents/`)

RepoIntel's read-only multi-agent layer sits on top of the repository intelligence engine (`ContextAssembler`, `RetrievalEngine`, `SQLiteStore`, Pinecone/FAISS vector store, and `DependencyGraph`), supporting two orchestration engines over the same `RunState`, 5 agents, `LLMClient` providers, `ToolRunner`, and guardrails:

- **Legacy plain-Python orchestrator** (`--engine legacy`, default): `run_multiagent()` in [orchestrator.py](file:///c:/RepoIntel/app/agents/orchestrator.py) (deprecated fallback).
- **LangGraph `StateGraph` orchestrator** (`--engine langgraph`): `app/agents/graph/` (`langgraph==1.2.25`, `langgraph-checkpoint-sqlite==3.1.3`) with SQLite checkpointing/resume, per-node `RetryPolicy`, update streaming, and Mermaid export.

## Orchestration Flow (`docs/graph.mmd`)

Agents never call each other directly. The compiled `StateGraph` ([build.py](file:///c:/RepoIntel/app/agents/graph/build.py)) routes `GraphState(RunState)` across discrete nodes and pure conditional edges ([routing.py](file:///c:/RepoIntel/app/agents/graph/routing.py)):

```mermaid
graph TD;
	__start__([__start__])
	input_guard(input_guard)
	router(router)
	base_context(base_context)
	planner(planner)
	prefetch(prefetch)
	retriever(retriever)
	analyst(analyst)
	verifier(verifier)
	output_guard(output_guard)
	degrade(degrade)
	finalize(finalize)
	__end__([__end__])
	__start__ --> input_guard;
	analyst -.-> degrade;
	analyst -.-> output_guard;
	analyst -.-> verifier;
	base_context --> planner;
	degrade --> finalize;
	input_guard -.-> degrade;
	input_guard -. continue .-> router;
	output_guard --> finalize;
	planner -.-> degrade;
	planner -. continue .-> prefetch;
	prefetch --> retriever;
	retriever -.-> analyst;
	retriever -.-> degrade;
	router -. continue .-> base_context;
	router -.-> degrade;
	verifier -.-> analyst;
	verifier -.-> degrade;
	verifier -.-> output_guard;
	finalize --> __end__;
	retriever -.-> retriever;
```

## State Flow & How to Add a Node

1. **State & Reducers (`app/agents/graph/state.py`):** `GraphState` subclasses `RunState` with `merge_evidence` (deduplicated merge by `evidence_id`) and `append_str` (for `scratchpad`). Nodes receive `GraphState` + `Deps` and return only changed fields.
2. **Adding a Node:**
   - Implement `my_node(state: GraphState, deps: Deps) -> dict[str, Any]` in `app/agents/graph/nodes.py`.
   - Add pure routing rules (if conditional) in `app/agents/graph/routing.py`.
   - Register it in `_wire_graph` inside `app/agents/graph/build.py` (wrapped with `traced_node` and optional `RetryPolicy`).
   - Re-export `docs/graph.mmd` (`export_graph_mermaid()`) so `test_exported_graph_mermaid_is_up_to_date` passes.

## Future Human-in-the-Loop (HITL) Extension Point

RepoIntel is currently read-only (`ToolRunner` forbids file/shell writes). If write or patch-application tools are added later, a LangGraph `interrupt_before=["apply_patch"]` (or `interrupt()` inside a dedicated `approval_gate` node placed **after `verifier` / `output_guard` and before any write node**) would pause execution using the existing SQLite `SqliteSaver` checkpointer and resume via `resume --run-id <id>` once the user approves.

## Roles & Least-Context Isolation

| Agent | Inputs Seen | Tools Allowed | Output Schema |
|---|---|---|---|
| `RouterAgent` | Task text only | None | `RouterOutput` (`ask` / `review` / `unanswerable` / `unsafe`, `token_budget`) |
| `PlannerAgent` | Task + PageRank `repo_map` | None | `PlannerOutput` (2–5 `PlanStep` items) |
| `RetrieverAgent` | Plan + compact scratchpad + evidence index | All 8 read-only tools via `ToolRunner` | `RetrieverAction` (`tool` or `finish`) |
| `AnalystAgent` | Curated `[E1..En]` pack (+ verifier feedback on retry) | None | `AnalystOutput` (`answer`, `claims`, `not_found`) |
| `VerifierAgent` | Draft + curated `[E1..En]` pack + `check_grounding` | None | `VerifierOutput` (`passed`, `unsupported_claims`, `feedback`) |

## Terminal Stop Reasons & Graceful Degradation

Every run terminates with exactly one `StopReason`: `completed`, `budget_exceeded`, `max_steps`, `verifier_failed_twice`, `guardrail_blocked`, `llm_unavailable`, or `no_evidence`. If the configured LLM is unreachable (`LLMUnavailable`) or a budget is exhausted (`LLMBudgetExceeded`), the orchestrator falls back gracefully to returning the engine's assembled `ContextPackage` in `RunState.degraded_context`.

## Baseline Mode

`run_baseline()` ([baseline.py](file:///c:/RepoIntel/app/agents/baseline.py)) performs one `ContextAssembler` lookup and one `AnalystOutput` LLM call so `eval` can measure whether multi-agent orchestration earns its extra tokens and latency.
