# Chapter 04 — LLM Layer & Framework Usage (Q1)

## 1. Purpose

RepoIntel isolates all language-model calls behind one small synchronous protocol, `LLMClient` (`app/llm/client.py:L27-L41`), so every provider shares identical transient retry logic, Pydantic JSON extraction/repair, cost accounting, SQLite caching, and offline cassette replay. Crucially, **none** of the LLM providers use LangChain's `ChatGoogleGenerativeAI`, `AgentExecutor`, or LCEL chains (`ADR-020`). Instead, **LangGraph** (`langgraph==1.2.25`) is used strictly for multi-agent graph orchestration in `app/agents/graph/`.

## 2. Diagram

```mermaid
flowchart LR
    Agent["Agent (Router/Planner/Retriever/Analyst/Verifier)"] --> Helper["run_agent_llm_call()<br/>app/agents/evidence.py"]
    Helper --> Client["LLMClient Protocol<br/>app/llm/client.py"]
    Client -->|"--provider ollama (default)"| Ollama["OllamaClient (httpx)<br/>app/llm/ollama.py"]
    Client -->|"--provider gemini + --allow-cloud"| Gemini["GeminiClient (google-genai SDK)<br/>app/llm/gemini.py"]
    Client -->|"--provider openrouter + --allow-cloud"| OR["OpenRouterClient (httpx)<br/>app/llm/openrouter.py"]
    Client -->|"--provider cassette"| Cas["RecordReplayClient<br/>app/llm/cassette.py"]
    Client -->|"unit tests"| Fake["FakeLLM<br/>app/llm/fake.py"]
```

## 3. Q1 Deep Dive: Where LangChain / LangGraph Is Used

### Framework Inventory Table

| Package | Pinned / Lock Version | File & Line | What It Is Used For |
|---|---|---|---|
| `langgraph` | `1.2.25` (`pyproject.toml:L12`) | `app/agents/graph/build.py:L11-L13` | `StateGraph`, `START`, `END`, `CompiledStateGraph`, `RetryPolicy` |
| `langgraph` | `1.2.25` | `app/agents/graph/runner.py:L15` | `GraphRecursionError` mapped to `StopReason.MAX_STEPS` |
| `langgraph-checkpoint-sqlite` | `3.1.3` (`pyproject.toml:L13`) | `app/agents/graph/checkpoint.py:L14-L15` | `SqliteSaver` and `JsonPlusSerializer(pickle_fallback=False)` |
| `langgraph-checkpoint` | `4.3.2` (transitive in `uv.lock`) | `tests/test_langgraph_features.py:L9` | Verifying `JsonPlusSerializer.pickle_fallback is False` |
| `langchain-core` / `langsmith` | Transitive in `uv.lock:L706-L715` | **0 imports in `app/`**; guarded in `app/agents/graph/tracing.py:L20-L41` | Pulled transitively by `langgraph`; **actively blocked** at startup via `enforce_no_cloud_tracing()` |

### Plain-Python vs Framework Boundary
- **Plain Python:** All 5 agents (`router.py`, `planner.py`, `retriever.py`, `analyst.py`, `verifier.py`), `LLMClient` + all 5 providers (`app/llm/`), `ToolRunner` + sandbox (`app/tools/`), all guardrails (`app/guardrails/`), `RunTracer` (`app/observability/`), all retrieval/indexing (`app/repository/`, `app/parsing/`, `app/storage/`, `app/embeddings/`, `app/retrieval/`, `app/graph/`, `app/context/`), and the default `--engine legacy` orchestrator (`app/agents/orchestrator.py`).
- **LangGraph (`StateGraph`):** Actually implemented and runnable via `--engine langgraph` (`app/main.py:L62-L66`, `app/cli_agents.py:L68-L108`). `--engine legacy` remains default until the latency parity gate passes (see Chapter 08 & `docs/DECISIONS.md`).
- **Provider calls:** **Zero** provider calls go through `langchain_google_genai`. `GeminiClient` (`app/llm/gemini.py:L48`) uses the official `google-genai` SDK directly so retries, timeouts, `usage_metadata`, and `temperature_effective` stay in our code (`ADR-020`).
- **What we deliberately do NOT use:** LangChain `AgentExecutor`/`create_react_agent`, LangChain `StructuredTool`, LCEL chains, LangChain memory/retrievers, and LangSmith hosted tracing (`docs/DECISIONS.md` ADR-021).
- **Hosted tracing guard:** `enforce_no_cloud_tracing(allow_cloud)` (`app/agents/graph/tracing.py:L25-L41`) refuses to start if `LANGSMITH_TRACING`, `LANGCHAIN_TRACING_V2`, `LANGSMITH_API_KEY`, or `LANGCHAIN_API_KEY` is set unless `--allow-cloud` is passed.

## 4. Walkthrough of `app/llm/`

| File | One-Line Job | Key Symbols & Line Refs |
|---|---|---|
| `app/llm/client.py` | Protocol, cost math, transient retry, JSON fence stripping & 1-shot schema repair | `LLMClient` (`:L27-L41`), `estimate_cost_usd` (`:L44-L52`), `call_with_transient_retry` (`:L55-L71`), `extract_json_payload` (`:L74-L92`), `parse_or_repair_structured` |
| `app/llm/models.py` | Shared message, response, and token-usage Pydantic models | `LLMMessage`, `TokenUsage` (`input_tokens`, `output_tokens`, `total_tokens`), `LLMResponse` |
| `app/llm/errors.py` | Typed exception hierarchy separating transient vs permanent failures | `LLMError` (`:L10`), `LLMTimeout` (`:L14`), `LLMRateLimit` (`:L18`), `LLMInvalidOutput` (`:L22`), `LLMUnavailable` (`:L26`), `LLMBudgetExceeded` (`:L30`) |
| `app/llm/ollama.py` | Local Ollama `/api/chat` client over `httpx` (`$0.00` cost) | `OllamaClient` |
| `app/llm/gemini.py` | Official `google-genai` client gated by `--allow-cloud` + `GEMINI_API_KEY` | `_supports_native_gemini_schema` (`:L31-L34`), `_extract_usage` (`:L37-L45`), `GeminiClient` (`:L48`) |
| `app/llm/openrouter.py` | OpenRouter `/chat/completions` client over `httpx`, gated by `--allow-cloud` + `OPENROUTER_API_KEY` | `OpenRouterClient` (`:L29`) |
| `app/llm/cache.py` | SQLite-backed `llm_cache` keyed by SHA-256 request hash | `LLMCache` |
| `app/llm/cassette.py` | Records and replays deterministic JSON responses offline by prompt+model hash | `RecordReplayClient` |
| `app/llm/fake.py` | Scripted in-memory `LLMClient` for deterministic unit tests | `RecordedCall` (`:L23`), `FakeLLM` (`:L32`) |

## 5. Worked Example, Design Decisions & Failure Modes

- **Worked Example (`task-1848` offline baseline run):** Running `ask --mode baseline --provider cassette --cassette evals\cassettes\baseline.json` replayed a recorded `AnalystOutput` JSON payload, validated it into Pydantic, and printed `[run_id=run_eecb071aa909 mode=baseline stop_reason=completed verified=True tokens=3672 (baseline=3672) cost=$0.00000 time=2322.5ms]`.
- **Design Decision:** `parse_or_repair_structured` gives the LLM **at most 1 repair prompt** before raising `LLMInvalidOutput` (`ADR-016`), preventing runaway retry loops on malformed JSON.
- **Failure Modes:** Calling `--provider gemini` or `--provider openrouter` without `--allow-cloud` raises `LLMUnavailable` immediately (`app/llm/gemini.py:L54-L58`, `app/llm/openrouter.py:L39-L43`). Calling `RecordReplayClient` with an unrecorded prompt hash raises `LLMUnavailable("Cassette miss...")`.

## 6. Try It Yourself

```powershell
.venv\Scripts\python.exe -m app.main ask --repo tests\fixtures\synthetic_booking_repo --query "What statuses can a Booking have in BookingStatus?" --mode baseline --provider cassette --cassette evals\cassettes\baseline.json --vector-backend faiss
```

## 7. Where It Is Tested

- `tests/test_llm_and_observability.py` — `FakeLLM`, JSON repair, transient retries, `LLMCache`, `RecordReplayClient`, cost math.
- `tests/test_bug_regressions.py` — `--allow-cloud` enforcement for Gemini and Pinecone.
- `tests/test_langgraph_features.py` — `enforce_no_cloud_tracing` (`test_cloud_tracing_guard_blocks_unless_allow_cloud`) and transient vs `LLMInvalidOutput` retry policy.

## 8. Self-Check

1. Which Python packages in `pyproject.toml` belong to LangGraph/LangChain, and where are they imported in `app/`?
2. Why does `GeminiClient` skip native `response_schema` when `additionalProperties` appears in the JSON schema (`app/llm/gemini.py:L31-L34`)?
3. What happens if `LANGSMITH_TRACING=true` is set in your shell and you run `--engine langgraph` without `--allow-cloud`?
