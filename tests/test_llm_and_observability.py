"""Phase 1 tests: LLM clients, retries, JSON repair, cassettes, cache, and observability."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel

from app.config import Settings
from app.llm import (
    FakeLLM,
    GeminiClient,
    LLMInvalidOutput,
    LLMMessage,
    LLMRateLimit,
    LLMResponseCache,
    LLMTimeout,
    LLMUnavailable,
    OllamaClient,
    OpenRouterClient,
    RecordReplayClient,
    TokenUsage,
    compute_request_hash,
    estimate_cost_usd,
)
from app.observability import (
    JsonTraceFormatter,
    RunMetrics,
    RunTracer,
    SQLiteAndJsonlSink,
    format_span_tree,
    list_runs,
    load_run_spans,
)
from app.storage.sqlite_store import SQLiteStore


class _Plan(BaseModel):
    steps: list[str]
    confidence: float


def test_fake_llm_structured_repair_and_invalid_failure() -> None:
    # 1. Valid JSON on first try (wrapped in markdown fence)
    llm = FakeLLM(['```json\n{"steps": ["search", "read"], "confidence": 0.9}\n```'])
    resp = llm.complete(
        [LLMMessage(role="user", content="plan")],
        response_model=_Plan,
    )
    assert isinstance(resp.parsed, _Plan)
    assert resp.parsed.steps == ["search", "read"]
    assert resp.retries == 0

    # 2. Invalid JSON -> 1 repair prompt succeeds
    llm_repair = FakeLLM(["not json", '{"steps": ["fixed"], "confidence": 0.8}'])
    repaired = llm_repair.complete(
        [LLMMessage(role="user", content="plan")],
        response_model=_Plan,
    )
    assert isinstance(repaired.parsed, _Plan)
    assert repaired.parsed.steps == ["fixed"]
    assert repaired.retries == 1

    # 3. Invalid twice -> raises LLMInvalidOutput (no infinite loop)
    llm_bad = FakeLLM(["bad1", "bad2"])
    with pytest.raises(LLMInvalidOutput):
        llm_bad.complete([LLMMessage(role="user", content="plan")], response_model=_Plan)


def test_retry_behavior_transient_vs_permanent() -> None:
    # Transient timeout + rate limit succeed on 3rd attempt
    llm = FakeLLM([LLMTimeout("t"), LLMRateLimit("rl"), "ok"], max_retries=2)
    resp = llm.complete([LLMMessage(role="user", content="hi")])
    assert resp.text == "ok"
    assert resp.retries == 2
    assert len(llm.calls) == 3

    # Permanent LLMUnavailable is NOT retried
    llm_down = FakeLLM([LLMUnavailable("down"), "should not reach"], max_retries=2)
    with pytest.raises(LLMUnavailable):
        llm_down.complete([LLMMessage(role="user", content="hi")])
    assert len(llm_down.calls) == 1


def test_ollama_client_http_mapping_and_gemini_guardrails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    class _FakeHttpxClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            pass

        def post(self, url: str, json: dict):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise httpx.ReadTimeout("slow")
            return httpx.Response(
                200,
                json={
                    "model": "qwen2.5-coder:7b",
                    "message": {"content": '{"steps": ["a"], "confidence": 0.95}'},
                    "prompt_eval_count": 120,
                    "eval_count": 30,
                },
            )

    monkeypatch.setattr(httpx, "Client", _FakeHttpxClient)
    monkeypatch.setattr("time.sleep", lambda _s: None)

    client = OllamaClient(Settings(llm_max_retries=1))
    resp = client.complete([LLMMessage(role="user", content="hi")], response_model=_Plan)
    assert isinstance(resp.parsed, _Plan)
    assert resp.usage.total_tokens == 150
    assert resp.cost_usd == 0.0
    assert resp.retries == 1

    # Cloud Gemini client checks allow_cloud=False and missing API key
    with pytest.raises(LLMUnavailable, match="disabled"):
        GeminiClient(Settings(), allow_cloud=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(LLMUnavailable, match="GEMINI_API_KEY"):
        GeminiClient(Settings(gemini_api_key=None), allow_cloud=True)

    # Cost table: local = 0, cloud = > 0
    usage = TokenUsage(input_tokens=1_000_000, output_tokens=500_000, total_tokens=1_500_000)
    assert estimate_cost_usd("qwen2.5-coder:7b", usage) == 0.0
    assert estimate_cost_usd("gemini-2.5-flash", usage) == pytest.approx(0.45)

    # OpenRouter client checks allow_cloud=False, missing API key, and HTTP/JSON handling
    with pytest.raises(LLMUnavailable, match="disabled"):
        OpenRouterClient(Settings(), allow_cloud=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(LLMUnavailable, match="OPENROUTER_API_KEY"):
        OpenRouterClient(Settings(openrouter_api_key=None), allow_cloud=True)

    or_calls = 0

    class _FakeOpenRouterHttp:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            pass

        def post(self, url: str, headers: dict, json: dict):
            nonlocal or_calls
            or_calls += 1
            assert "Bearer sk-or-test" in headers["Authorization"]
            if or_calls == 1:
                raise httpx.ReadTimeout("timeout")
            return httpx.Response(
                200,
                json={
                    "model": "google/gemini-2.5-flash",
                    "choices": [
                        {"message": {"content": '{"steps": ["step1"], "confidence": 0.9}'}}
                    ],
                    "usage": {
                        "prompt_tokens": 100,
                        "completion_tokens": 25,
                        "total_tokens": 125,
                        "cost": 0.00012,
                    },
                },
            )

    monkeypatch.setattr(httpx, "Client", _FakeOpenRouterHttp)
    or_client = OpenRouterClient(
        Settings(openrouter_api_key="sk-or-test", llm_max_retries=1),
        allow_cloud=True,
    )
    or_resp = or_client.complete([LLMMessage(role="user", content="hi")], response_model=_Plan)
    assert isinstance(or_resp.parsed, _Plan)
    assert or_resp.usage.total_tokens == 125
    assert or_resp.cost_usd == pytest.approx(0.00012)
    assert or_resp.retries == 1

    # Verify extract_json_payload fixes missing quote around colon (`"steps: ..."` typo)
    from app.llm.client import extract_json_payload

    fixed = extract_json_payload('{\n  "steps": ["a"],\n  "confidence": 0.9,\n}')
    assert _Plan.model_validate_json(fixed).steps == ["a"]
    fixed_colon = extract_json_payload('{\n  "name: ok",\n}')
    assert json.loads(fixed_colon) == {"name": "ok"}


def test_cassette_record_replay_and_sqlite_cache(tmp_path: Path) -> None:
    cassette_file = tmp_path / "cassette.json"
    msgs = [LLMMessage(role="user", content="explain")]

    recorder = RecordReplayClient(cassette_file, FakeLLM([_Plan(steps=["x"], confidence=1.0)]))
    first = recorder.complete(msgs, response_model=_Plan)
    assert first.cached is False
    assert cassette_file.is_file()

    # Pure offline replay (inner=None) returns identical parsed model
    replayer = RecordReplayClient(
        cassette_file, inner=None, model_name="fake-llm", replay_only=True
    )
    second = replayer.complete(msgs, response_model=_Plan)
    assert second.cached is True
    assert isinstance(second.parsed, _Plan)
    assert second.parsed.steps == ["x"]

    # SQLite response cache
    store = SQLiteStore(tmp_path / "index.db")
    cache = LLMResponseCache(store)
    req_hash = compute_request_hash("fake-llm", msgs, 0.0, _Plan)
    assert cache.get(req_hash, _Plan) is None
    cache.put(req_hash, first)
    hit = cache.get(req_hash, _Plan)
    assert hit is not None and hit.cached is True
    assert isinstance(hit.parsed, _Plan)


def test_observability_nested_spans_sqlite_jsonl_and_redaction(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "index.db")
    sink = SQLiteAndJsonlSink(store, tmp_path / "traces")
    tracer = RunTracer(run_id="run_test1", exporters=[sink])

    formatter = JsonTraceFormatter()
    fake_secret = "sk-proj-1234567890abcdef1234567890abcdef"

    with (
        tracer.span("agent_run", "run", task="how does auth work"),
        tracer.span("router", "agent", note=f"token={fake_secret}"),
    ):
        rec = logging.LogRecord(
            "app.test", logging.INFO, "", 1, f"leaked {fake_secret}", (), None
        )
        formatted_log = json.loads(formatter.format(rec))
        assert formatted_log["run_id"] == "run_test1"
        assert formatted_log["span_id"] is not None
        assert fake_secret not in formatted_log["message"]
        assert "[REDACTED:" in formatted_log["message"]

        with tracer.span("ollama_call", "llm_call", model="qwen2.5-coder:7b"):
            pass

    tracer.record_run_metrics(
        RunMetrics(
            run_id="run_test1",
            task="how does auth work",
            mode="multiagent",
            stop_reason="completed",
            total_latency_ms=42.0,
            input_tokens=100,
            output_tokens=40,
            total_tokens=140,
            cost_usd=0.0,
            tool_calls=2,
            retries=0,
            verifier_outcome="pass",
        )
    )

    spans = load_run_spans(store, "run_test1")
    assert len(spans) == 3
    by_name = {s.name: s for s in spans}
    assert by_name["agent_run"].parent_id is None
    assert by_name["router"].parent_id == by_name["agent_run"].span_id
    assert by_name["ollama_call"].parent_id == by_name["router"].span_id
    assert fake_secret not in json.dumps(by_name["router"].attributes)
    assert "[REDACTED:" in by_name["router"].attributes["note"]

    jsonl_lines = (tmp_path / "traces" / "run_test1.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(jsonl_lines) == 3

    runs = list_runs(store)
    assert len(runs) == 1
    assert runs[0].stop_reason == "completed"

    tree_str = format_span_tree(spans)
    assert "[run] agent_run" in tree_str
    assert "  [agent] router" in tree_str
    assert "    [llm_call] ollama_call" in tree_str
