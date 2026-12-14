"""Integration tests for the Streamlit UI HTTP/SSE client against FastAPI TestClient."""

from __future__ import annotations

import zipfile
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agents.models import (
    AnalystClaim,
    AnalystOutput,
    PlannerOutput,
    PlanStep,
    RetrieverAction,
    RouterOutput,
    VerifierOutput,
)
from app.api.main import create_app
from app.config import Settings
from app.infra.api_keys import ApiKeyRepository
from app.llm.fake import FakeLLM
from ui.client import ApiClientError, RepoIntelApiClient


def _cfg(tmp_path: Path) -> Settings:
    return Settings(
        env="dev",
        storage_root=tmp_path / "data",
        embedding_provider="hash",
        vector_backend="faiss",
        embedded_worker=False,
        max_run_tokens=16000,
    )


def _make_zip(path: Path) -> bytes:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "repo/src/booking.py",
            'def helper(x: str) -> str:\n'
            '    """Helper."""\n'
            "    return x.strip()\n\n"
            'def create_booking(user_id: str) -> str:\n'
            '    """Create booking."""\n'
            "    return helper(user_id)\n",
        )
    return path.read_bytes()


def _happy_llm_responses() -> list[object]:
    return [
        RouterOutput(task_type="ask", token_budget=16000, reason="ask"),
        PlannerOutput(
            sub_questions=["How does create_booking work?"],
            steps=[
                PlanStep(
                    objective="Find create_booking",
                    tool_hint="get_symbol",
                    query_or_symbol="create_booking",
                    sub_question="How does create_booking work?",
                )
            ],
        ),
        RetrieverAction(action="finish", reason="done"),
        AnalystOutput(
            answer="create_booking calls helper(user_id) [E1].",
            claims=[AnalystClaim(statement="Calls helper.", evidence_ids=["E1"])],
            answered_sub_questions=["How does create_booking work?"],
        ),
        VerifierOutput(passed=True, verification_status="VERIFIED"),
    ]


def test_ui_client_end_to_end_with_test_client(tmp_path: Path) -> None:
    app = create_app(_cfg(tmp_path), load_models=False)
    zip_bytes = _make_zip(tmp_path / "repo.zip")

    with TestClient(app) as http:
        key_repo = ApiKeyRepository(app.state.db)
        _, user_key = key_repo.create_key(name="ui-user", scopes=["read", "write"], owner_id="u1")
        _, admin_key = key_repo.create_key(
            name="ui-admin", scopes=["read", "write", "admin"], owner_id="admin"
        )

        client = RepoIntelApiClient(api_key=user_key, http_client=http)
        admin_client = RepoIntelApiClient(api_key=admin_key, http_client=http)

        assert client.health_live()["status"] == "ok"
        ready = client.health_ready()
        assert "checks" in ready
        meta = client.meta_providers()
        assert "engines" in meta and "providers" in meta

        created = client.upload_repo_zip(
            filename="repo.zip", content=zip_bytes, idempotency_key="ui-up-1"
        )
        repo_id = created["id"]
        assert app.state.worker.run_once() is True

        detail = client.get_repo(repo_id)
        assert detail["status"] == "ready"
        repos = client.list_repos()
        assert repos["total"] == 1

        files = client.list_files(repo_id)
        assert files["total"] >= 1
        rel_path = files["items"][0]["relative_path"]
        content = client.get_file_content(repo_id, path=rel_path, start_line=1, end_line=10)
        assert "create_booking" in content["content"]

        repo_map = client.get_repo_map(repo_id, token_budget=800)
        assert "repo_map" in repo_map

        symbols = client.list_symbols(repo_id, q="create_booking")
        assert symbols["total"] >= 1
        sym_id = symbols["items"][0]["id"]
        rels = client.get_symbol_relations(repo_id, sym_id)
        assert isinstance(rels, dict)
        graph = client.get_graph(repo_id, file_prefix="src/")
        assert "nodes" in graph and "edges" in graph

        hits = client.search(repo_id, query="create_booking", k=5)
        assert len(hits["hits"]) >= 1
        ctx = client.build_context(repo_id, query="create_booking", token_budget=2000)
        assert "total_token_count" in ctx and "relevant_symbols" in ctx

        app.state.run_service.llm_factory = lambda *_args: FakeLLM(_happy_llm_responses())
        run_created = client.create_run(
            repo_id=repo_id,
            task_type="ask",
            query="How does create_booking work?",
            mode="multiagent",
            engine="langgraph",
            budget_tokens=12000,
        )
        run_id = run_created["id"]
        assert app.state.worker.run_once() is True

        events = list(client.stream_run_events(run_id))
        assert len(events) >= 2
        assert events[-1].event == "run.completed"

        run_detail = client.get_run(run_id)
        assert run_detail["status"] == "completed"
        assert run_detail["verified"] is True
        assert "tokens_total" in run_detail
        assert "create_booking" in (run_detail["answer"] or "")

        ev_pack = client.get_run_evidence(run_id)
        assert len(ev_pack) >= 1
        trace = client.get_run_trace(run_id)
        assert len(trace["spans"]) >= 1

        runs = client.list_runs(repository_id=repo_id)
        assert runs["total"] == 1
        jobs = client.list_jobs(repository_id=repo_id)
        assert jobs["total"] >= 2
        usage = client.usage()
        assert "total_runs" in usage

        datasets = admin_client.list_eval_datasets()
        assert isinstance(datasets, list)
        metrics_text = admin_client.metrics()
        assert "http_requests_total" in metrics_text or "# HELP" in metrics_text


def test_ui_client_raises_structured_errors(tmp_path: Path) -> None:
    app = create_app(_cfg(tmp_path), load_models=False)
    with TestClient(app) as http:
        key_repo = ApiKeyRepository(app.state.db)
        _, user_key = key_repo.create_key(name="u", scopes=["read"], owner_id="u1")

        bad_client = RepoIntelApiClient(api_key="invalid-key", http_client=http)
        with pytest.raises(ApiClientError) as exc_401:
            bad_client.list_repos()
        assert exc_401.value.status_code == 401

        non_admin = RepoIntelApiClient(api_key=user_key, http_client=http)
        with pytest.raises(ApiClientError) as exc_403:
            non_admin.list_eval_datasets()
        assert exc_403.value.status_code == 403


def test_ui_client_wraps_connection_errors() -> None:
    def _fail(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with httpx.Client(transport=httpx.MockTransport(_fail), base_url="http://127.0.0.1:9999") as c:
        client = RepoIntelApiClient(base_url="http://127.0.0.1:9999", http_client=c)
        with pytest.raises(ApiClientError) as exc:
            client.list_repos()
        assert exc.value.status_code == 0
        assert exc.value.code == "connection_error"


def test_ui_visual_diagram_builders() -> None:
    from ui.visuals import (
        badge_html,
        build_dependency_dot,
        build_pipeline_dot,
        build_symbol_relations_dot,
        parse_repo_map_ranks,
        status_tone,
    )

    dot = build_dependency_dot(
        nodes=[
            {
                "id": "n1",
                "qualified_name": "Svc.register",
                "file_path": "src/svc.py",
                "node_type": "method",
            },
            {
                "id": "n2",
                "qualified_name": "Repo.save",
                "file_path": "src/repo.py",
                "node_type": "method",
            },
        ],
        edges=[{"source": "n1", "target": "n2", "relationship_type": "calls", "confidence": 0.9}],
    )
    assert "digraph RepoGraph" in dot
    assert "register" in dot and "save" in dot and "calls (0.90)" in dot

    ego = build_symbol_relations_dot(
        "Svc.register",
        {
            "callers": [{"qualified_name": "Ctrl.post"}],
            "callees": [{"qualified_name": "Repo.save"}],
        },
    )
    assert "digraph SymbolEgo" in ego
    assert "Ctrl.post" in ego and "Repo.save" in ego

    pipe = build_pipeline_dot({"input_guard", "router"}, active="planner")
    assert "digraph Pipeline" in pipe
    assert '"planner"' in pipe

    ranks = parse_repo_map_ranks("src/svc.py (rank=0.250)\nsrc/repo.py (score=0.125)")
    assert ranks == {"src/svc.py": 0.25, "src/repo.py": 0.125}
    assert status_tone("ready") == "success"
    assert "ri-pill" in badge_html("VERIFIED", "success")
