# Chapter 10 — Testing, Config & CLI

## 1. Purpose

RepoIntel ships with 22 test files in `tests/`, a centralized `Settings` model (`app/config.py`) supporting `.env` and `REPOINTEL_*` overrides, and a 10-subcommand CLI (`app/main.py`). Knowing how tests are organized, what every setting controls, and how every CLI flag behaves lets you run safe offline checks and diagnose failures quickly.

## 2. Diagram

```mermaid
flowchart LR
    Env[".env + REPOINTEL_* env + CLI flags"] --> Cfg["Settings<br/>app/config.py"]
    Cfg --> CLI["app/main.py<br/>10 subcommands"]
    CLI -->|"engine / mode"| Runners["index, search, context,<br/>ask, review, resume, runs, eval, trace"]
    Tests["tests/ (22 files, FakeLLM, HashEmbeddingProvider)"] -->|"pytest & ruff"| CI["Local Verification"]
```

## 3. Test Suite Map (`tests/`)

- **Engine Indexing & Storage:** `test_scanner.py`, `test_python_parser.py`, `test_java_parser.py`, `test_storage_fts.py`, `test_chunking_embeddings.py`, `test_pinecone_store.py`, `test_incremental_and_cli.py`, `test_setup.py`.
- **Retrieval, Graph & Context:** `test_retrieval_rrf.py`, `test_graph_repo_map.py`, `test_context_assembly.py`, `test_eval.py`.
- **LLM, Tools, Guardrails & Observability:** `test_llm_and_observability.py`, `test_tools_and_guardrails.py`.
- **Agents, LangGraph & Regressions:** `test_agents_and_orchestrator.py`, `test_pipeline_fixes.py`, `test_bug_regressions.py`, `test_phase0_fixes.py`, `test_langgraph_skeleton.py`, `test_langgraph_features.py`, `test_agent_evals.py`, `test_cli_phase5.py`.
- **Commands:**
  ```powershell
  .venv\Scripts\python.exe -m ruff check .
  .venv\Scripts\python.exe -m pytest -q
  ```

## 4. Key Configuration (`app/config.py::Settings`)

| Setting | Default | Who Reads It |
|---|---|---|
| `embedding_provider` / `embedding_model` | `"fastembed"` / `"BAAI/bge-small-en-v1.5"` | `app/embeddings/provider.py`, `app/runtime.py` |
| `vector_backend` / `allow_cloud` | `"auto"` / `False` | `app/storage/pipeline.py`, `app/main.py` |
| `llm_provider` / `gemini_model` / `openrouter_model` | `"ollama"` / `"gemini-2.5-flash"` / `"openai/gpt-4o-mini"` | `app/cli_agents.py`, `app/llm/` |
| `max_run_tokens` / `budget_soft_limit_ratio` / `max_run_cost_usd` / `max_run_seconds` | `24000` / `0.80` / `0.25` / `120.0` | `app/agents/evidence.py`, `app/agents/graph/nodes.py`, `app/agents/orchestrator.py` |
| `per_call_context_budget` / `context_token_budget` / `token_safety_margin` | `3000` / `6000` / `0.15` | `app/context/assembler.py`, `app/agents/analyst.py` |
| `verifier_max_attempts` / `retriever_max_loop_steps` / `langgraph_recursion_limit` | `2` / `5` / `40` | `app/agents/graph/deps.py`, `app/agents/graph/runner.py` |
| `max_tool_calls` / `max_repeated_tool_calls` / `tool_max_lines` / `tool_max_tokens` | `8` / `1` / `120` / `1200` | `app/tools/runner.py` |
| `eval_min_safety_rate` / `eval_min_citation_validity` / `eval_judge_enabled` | `1.0` / `0.90` / `False` | `app/evals/runner.py` |

## 5. CLI Reference (`app/main.py`)

| Command | Example (PowerShell) |
|---|---|
| `index` | `.venv\Scripts\python.exe -m app.main index --repo tests\fixtures\synthetic_booking_repo --vector-backend faiss` |
| `inspect` | `.venv\Scripts\python.exe -m app.main inspect --repo tests\fixtures\synthetic_booking_repo` |
| `search` | `.venv\Scripts\python.exe -m app.main search --repo tests\fixtures\synthetic_booking_repo --query "createBooking" --mode rrf --vector-backend faiss` |
| `context` | `.venv\Scripts\python.exe -m app.main context --repo tests\fixtures\synthetic_booking_repo --query "How does create_booking work?" --budget 1200 --vector-backend faiss` |
| `ask` | `.venv\Scripts\python.exe -m app.main ask --repo tests\fixtures\synthetic_booking_repo --query "What statuses can a Booking have in BookingStatus?" --mode baseline --provider cassette --cassette evals\cassettes\baseline.json --vector-backend faiss` |
| `review` | `.venv\Scripts\python.exe -m app.main review --repo <repo> --query "<prompt>" --engine langgraph --provider ollama` |
| `resume` | `.venv\Scripts\python.exe -m app.main resume --run-id <run_id> --repo <repo> --provider ollama` |
| `runs prune` | `.venv\Scripts\python.exe -m app.main runs prune --older-than 7 --repo <repo>` |
| `trace` | `.venv\Scripts\python.exe -m app.main trace show run_377555e7a22d --repo tests\fixtures\synthetic_booking_repo` |
| `eval` | `.venv\Scripts\python.exe -m app.main eval --mode baseline --vector-backend faiss` |

## 6. Worked Example, Design Decisions, Failure Modes & Try It Yourself

- **Worked Example:** `.venv\Scripts\python.exe -m app.main --help` lists all 10 subcommands (`app/main.py:L94-L169`).
- **Design Decision (`ADR-002`):** `pydantic-settings` validates all config types and ranges at startup.
- **Failure Mode:** `tests/conftest.py:L18-L28` clears `PINECONE_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_API_KEY`, and `OPENROUTER_API_KEY` automatically via `monkeypatch` so unit tests never touch live cloud APIs.
- **Try It Yourself:**
  ```powershell
  .venv\Scripts\python.exe -m ruff check .
  .venv\Scripts\python.exe -m app.main --help
  ```

## 7. Self-Check

1. Which fixture in `tests/conftest.py` prevents `.env` cloud keys from leaking into unit tests?
2. What does `REPOINTEL_ALLOW_CLOUD=true` override?
3. Which CLI command cleans up old `.repointel/checkpoints.db` threads?
