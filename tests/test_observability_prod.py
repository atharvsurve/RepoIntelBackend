"""Tests for production retrieval, LLM, Prometheus, correlation, error, and OTLP observability."""

from __future__ import annotations

import json
import logging
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.agents.baseline import flush_run_metrics, make_run_tracer, run_baseline
from app.agents.models import AnalystClaim, AnalystOutput, RunState, StopReason
from app.api.errors import ForbiddenError, UnauthorizedError
from app.api.main import create_app
from app.config import Settings
from app.context import ContextAssembler
from app.infra.api_keys import ApiKeyRepository
from app.llm import (
    LLMInvalidOutput,
    LLMRateLimit,
    LLMResponse,
    LLMTimeout,
    LLMUnavailable,
    TokenUsage,
)
from app.observability import (
    ErrorCategory,
    JsonTraceFormatter,
    OtlpSpanExporter,
    RunTracer,
    SQLiteAndJsonlSink,
    classify_exception,
    format_span_tree,
    load_run_spans,
    reset_correlation_context,
    set_correlation_context,
)
from app.storage.pipeline import index_repository, resolve_db_path
from app.storage.sqlite_store import SQLiteStore
from app.tools.sandbox import ToolSecurityError


def _make_sample_repo(repo: Path) -> None:
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "service.py").write_text(
        'def process_payment(order_id: str) -> bool:\n'
        '    """Process payment for an order."""\n'
        "    return bool(order_id)\n",
        encoding="utf-8",
    )


def test_nested_retrieval_and_context_assembly_spans(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _make_sample_repo(repo)
    cfg = Settings(
        embedding_provider="hash",
        vector_backend="faiss",
        allow_cloud=False,
        data_dir=tmp_path / ".ri",
    )
    index_repository(repo, cfg)

    tracer = make_run_tracer(repo, cfg, "run_ret_test")
    tok = set_correlation_context(request_id="req_corr_123", operation="test_assemble")
    try:
        with tracer.span("run_root", "run"):
            pkg = ContextAssembler(cfg).assemble(repo, "process_payment", total_budget=2000)
            assert pkg.total_token_count > 0
    finally:
        reset_correlation_context(tok)

    names = [sp.name for sp in tracer.spans]
    for expected in (
        "retrieval:query_preprocess",
        "retrieval:keyword_fts5",
        "retrieval:vector_search",
        "retrieval:structural",
        "retrieval:rrf_fusion",
        "retrieval:rerank",
        "retrieval:graph_expansion",
        "retrieval:repo_map_pagerank",
        "context:assemble",
        "context:evidence_pack",
    ):
        assert expected in names

    by_name = {sp.name: sp for sp in tracer.spans}
    assert by_name["retrieval:keyword_fts5"].parent_id == by_name["context:assemble"].span_id
    assert by_name["retrieval:keyword_fts5"].attributes["http_request_id"] == "req_corr_123"
    assert "process_payment" not in json.dumps(by_name["retrieval:query_preprocess"].attributes)
    assert "Retrieval, Correlation & Error Summary" in format_span_tree(tracer.spans)


def test_llm_enhanced_observability_actual_vs_estimated_and_cache(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _make_sample_repo(repo)
    cfg = Settings(
        embedding_provider="hash",
        vector_backend="faiss",
        allow_cloud=False,
        data_dir=tmp_path / ".ri",
    )
    index_repository(repo, cfg)

    class _MetadataLLM:
        model_name = "fake-model"

        def complete(
            self,
            messages: list[object],
            *,
            response_model: object = None,
            temperature: float = 0.0,
            max_tokens: int = 1024,
        ) -> LLMResponse:
            return LLMResponse(
                text='{"answer":"process_payment returns bool [E1].","claims":[]}',
                parsed=AnalystOutput(
                    answer="process_payment returns bool [E1].",
                    claims=[AnalystClaim(statement="returns bool", evidence_ids=["E1"])],
                ),
                usage=TokenUsage(input_tokens=120, output_tokens=30, total_tokens=150),
                model="fake-model",
                provider="openrouter",
                request_id="or_req_999",
                finish_reason="stop",
                cost_usd=0.00025,
                actual_cost_usd=None,
                usage_is_estimated=False,
                cached=True,
                retries=1,
            )

    state = run_baseline(repo, "How does process_payment work?", _MetadataLLM(), cfg)  # type: ignore[arg-type]
    assert state.stop_reason == StopReason.COMPLETED
    spans = load_run_spans(SQLiteStore(resolve_db_path(repo, cfg)), state.run_id)
    llm_spans = [sp for sp in spans if sp.kind == "llm_call"]
    assert len(llm_spans) == 1
    attrs = llm_spans[0].attributes
    assert attrs["provider"] == "openrouter"
    assert attrs["request_id"] == "or_req_999"
    assert attrs["finish_reason"] == "stop"
    assert attrs["cached"] is True
    assert attrs["actual_input_tokens"] == 120
    assert attrs["actual_cost_usd"] is None


def test_error_classification_and_redaction() -> None:
    assert classify_exception(LLMTimeout("t")) == ErrorCategory.LLM_TIMEOUT
    assert classify_exception(LLMRateLimit("r")) == ErrorCategory.LLM_RATE_LIMIT
    assert classify_exception(LLMInvalidOutput("i")) == ErrorCategory.LLM_INVALID_RESPONSE
    assert classify_exception(LLMUnavailable("u")) == ErrorCategory.LLM_PROVIDER_ERROR
    assert classify_exception(UnauthorizedError("u")) == ErrorCategory.AUTHENTICATION_FAILURE
    assert classify_exception(ForbiddenError("f")) == ErrorCategory.AUTHORIZATION_FAILURE
    assert classify_exception(ToolSecurityError("s")) == ErrorCategory.TOOL_EXECUTION_FAILURE
    assert classify_exception(sqlite3.OperationalError("db")) == ErrorCategory.DATABASE_ERROR

    fmt = JsonTraceFormatter()
    tok = set_correlation_context(
        request_id="req_abc", operation="run", error_category="LLM_TIMEOUT"
    )
    try:
        rec = logging.LogRecord(
            "test",
            logging.ERROR,
            __file__,
            1,
            "secret ghp_1234567890abcdefghij1234567890abcd",
            (),
            None,
        )
        out = json.loads(fmt.format(rec))
        assert out["request_id"] == "req_abc"
        assert out["error_category"] == "LLM_TIMEOUT"
        assert "ghp_" not in out["message"]
        assert "[REDACTED:" in out["message"]
    finally:
        reset_correlation_context(tok)


def test_concurrent_correlation_context_isolation() -> None:
    def _worker(idx: int) -> tuple[str | None, str | None]:
        tok = set_correlation_context(request_id=f"req_{idx}", operation=f"op_{idx}")
        try:
            tracer = RunTracer(run_id=f"run_{idx}")
            with tracer.span("work", "agent") as attrs:
                return attrs.get("http_request_id"), tracer.run_id
        finally:
            reset_correlation_context(tok)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_worker, range(8)))
    for idx, (req_id, run_id) in enumerate(results):
        assert req_id == f"req_{idx}"
        assert run_id == f"run_{idx}"


def test_otlp_exporter_and_failure_isolation(tmp_path: Path) -> None:
    sent: list[dict[str, object]] = []

    def _ok_handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={})

    with httpx.Client(transport=httpx.MockTransport(_ok_handler)) as hc:
        otlp = OtlpSpanExporter(
            "http://collector:4318", service_name="repointel-test", http_client=hc
        )
        tracer = RunTracer(run_id="run_otlp", exporters=[otlp])
        with tracer.span("agent:router", "agent", step=1):
            pass
        flush_run_metrics(
            tracer,
            RunState(run_id="run_otlp", repo_root=str(tmp_path), task="q"),
            10.0,
            None,
        )
    assert len(sent) == 1
    assert "resourceSpans" in sent[0]

    # Collector failure must NOT crash agent runs
    def _fail_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("collector down")

    with httpx.Client(transport=httpx.MockTransport(_fail_handler)) as hc:
        broken = OtlpSpanExporter("http://collector:4318", http_client=hc)
        tracer2 = RunTracer(run_id="run_otlp_fail", exporters=[broken])
        with tracer2.span("agent:router", "agent"):
            pass
        broken.flush()


def test_prometheus_metrics_endpoint_and_disabled_mode(tmp_path: Path) -> None:
    cfg = Settings(
        env="dev",
        storage_root=tmp_path / "data",
        embedding_provider="hash",
        vector_backend="faiss",
        allow_cloud=False,
        embedded_worker=False,
    )
    app = create_app(cfg, load_models=False)
    with TestClient(app) as client:
        _, admin_key = ApiKeyRepository(app.state.db).create_key(
            name="adm", scopes=["read", "write", "admin"], owner_id="admin"
        )
        r = client.get("/metrics", headers={"Authorization": f"Bearer {admin_key}"})
        assert r.status_code == 200
        assert "repointel_http_requests_total" in r.text
        assert "repointel_llm_calls_total" in r.text
        assert "repointel_retrieval_duration_seconds" in r.text
        assert "repointel_indexing_duration_seconds" in r.text

    # Disabled observability does not crash startup
    cfg_off = cfg.model_copy(
        update={
            "storage_root": tmp_path / "data2",
            "observability_enabled": False,
            "prometheus_enabled": False,
        }
    )
    tr_off = make_run_tracer(tmp_path, cfg_off, "run_off")
    assert tr_off.enabled is False
    app_off = create_app(cfg_off, load_models=False)
    with TestClient(app_off) as client_off:
        _, admin_key2 = ApiKeyRepository(app_off.state.db).create_key(
            name="adm2", scopes=["read", "write", "admin"], owner_id="admin"
        )
        resp_off = client_off.get("/metrics", headers={"Authorization": f"Bearer {admin_key2}"})
        assert resp_off.status_code == 404


def test_sqlite_and_jsonl_sink_toggles(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "idx.db")
    sink = SQLiteAndJsonlSink(store, tmp_path / "traces", sqlite_enabled=True, jsonl_enabled=True)
    tracer = RunTracer(run_id="run_sink", exporters=[sink])
    with tracer.span("agent:router", "agent"):
        pass
    assert (tmp_path / "traces" / "run_sink.jsonl").is_file()
    assert len(load_run_spans(store, "run_sink")) == 1
