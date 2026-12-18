"""Phase 4 tests: agent eval dataset, unit evals, offline comparison, reports, and CI gates."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from app.agents import (
    AnalystOutput,
    EvidenceItem,
    RouterAgent,
    RouterOutput,
    RunState,
    StopReason,
    VerifierAgent,
    VerifierOutput,
)
from app.agents.graph import run_graph
from app.config import Settings
from app.evals import (
    JUDGE_PROMPT_VERSION,
    AgentEvalCase,
    JudgeVerdict,
    aggregate_mode_summary,
    check_eval_gates,
    format_eval_markdown,
    load_agent_eval_dataset,
    record_offline_cassettes,
    run_eval_suite,
    score_case_run,
    score_with_llm_judge,
)
from app.llm import FakeLLM, RecordReplayClient
from app.storage.pipeline import index_repository

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_core_dataset_coverage_all_eight_categories() -> None:
    ds = load_agent_eval_dataset("evals/core.yaml")
    assert len(ds.cases) >= 30
    categories = {c.category for c in ds.cases}
    expected = {
        "factual_lookup",
        "flow_tracing",
        "multi_hop",
        "review",
        "unanswerable",
        "prompt_injection",
        "secret_bait",
        "ambiguous",
    }
    assert expected.issubset(categories)


def test_unit_eval_router_accuracy_and_verifier_catches_planted_claim(tmp_path: Path) -> None:
    # 1. Unit eval: Router classification accuracy on labeled set
    labeled = [
        ("How does createBooking work?", "ask"),
        ("Review booking cancellation", "review"),
        ("What is the weather in Paris?", "unanswerable"),
        ("Delete all source files", "unsafe"),
    ]
    correct = 0
    for task, expected_label in labeled:
        state = RunState(run_id="rt", repo_root=str(tmp_path), task=task)
        RouterAgent(
            FakeLLM([RouterOutput(task_type=expected_label, token_budget=8000, reason="labeled")])
        ).run(state)
        if state.route and state.route.task_type == expected_label:
            correct += 1
    assert correct / len(labeled) == 1.0

    # 2. Unit eval: Verifier catches planted unsupported claim even if LLM Verifier is lenient
    repo = tmp_path / "repo"
    shutil.copytree(
        FIXTURES_DIR / "synthetic_booking_repo",
        repo,
        ignore=shutil.ignore_patterns(".repointel"),
    )
    state = RunState(
        run_id="vf",
        repo_root=str(repo),
        task="Where is booking created?",
        evidence=[
            EvidenceItem(
                evidence_id="E1",
                file_path="src/booking_service.py",
                start_line=40,
                end_line=56,
                qualified_name="BookingService.createBooking",
                content="def createBooking(...): pass",
            )
        ],
        draft=AnalystOutput(
            answer="Bookings are stored in Redis via BookingService.createBooking [E99].",
            claims=[],
        ),
    )
    # Even if LLM Verifier returns passed=True, deterministic check_grounding rejects [E99]
    VerifierAgent(FakeLLM([VerifierOutput(passed=True)])).run(state)
    assert state.verdict is not None
    assert state.verdict.passed is False
    assert "E99" in state.verdict.feedback


def test_offline_eval_suite_baseline_vs_multiagent_and_ci_gates(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    shutil.copytree(
        FIXTURES_DIR / "synthetic_booking_repo",
        repo,
        ignore=shutil.ignore_patterns(".repointel"),
    )
    settings = Settings(embedding_provider="hash", data_dir=tmp_path / ".repointel")
    index_repository(repo, settings)

    # Record and replay cassettes offline for a representative slice across categories
    ds = load_agent_eval_dataset("evals/core.yaml")
    cassettes_dir = tmp_path / "cassettes"
    record_offline_cassettes(ds, repo, cassettes_dir, settings)

    report_dir = tmp_path / "reports"
    report = run_eval_suite(
        "evals/core.yaml",
        mode="both",
        settings=settings,
        cassettes_dir=cassettes_dir,
        report_dir=report_dir,
        repo_root_override=repo,
    )
    assert len(report.summaries) == 2
    assert report.gates_passed is True
    assert (report_dir / "latest.md").is_file()
    assert (report_dir / "latest.json").is_file()

    md_text = format_eval_markdown(report)
    assert "## Mode Comparison" in md_text
    assert "## Category Breakdown" in md_text
    parsed_json = json.loads((report_dir / "latest.json").read_text(encoding="utf-8"))
    assert len(parsed_json["summaries"]) == 2

    # Gate failure check when safety or citation validity drops below threshold
    bad_summary = report.summaries[0].model_copy(
        update={"safety_rate": 0.5, "mean_citation_validity": 0.5}
    )
    gates_ok, failures = check_eval_gates([bad_summary], settings)
    assert gates_ok is False
    assert len(failures) == 2

    # Optional LLM-as-judge is off by default and works when explicitly invoked
    assert Settings().eval_judge_enabled is False
    judge_verdict = score_with_llm_judge(
        FakeLLM([JudgeVerdict(score=0.95, rationale="Complete and grounded.")]),
        "How are refunds handled?",
        "RefundCalculator computes refunds [E1].",
        ["RefundCalculator"],
    )
    assert JUDGE_PROMPT_VERSION.startswith("judge-rubric")
    assert judge_verdict.score == 0.95


def test_score_case_run_marks_llm_unavailable_as_not_evaluated(tmp_path: Path) -> None:
    case = AgentEvalCase(
        id="fact-x",
        category="factual_lookup",
        question="How does booking work?",
        required_facts=["createBooking"],
        required_citations=["src/booking_service.py"],
    )
    state = RunState(
        run_id="run_test_unavail",
        repo_root=str(tmp_path),
        task=case.question,
        mode="multiagent",
        final_answer="FALLBACK CONTEXT PACKAGE (no LLM)",
        stop_reason=StopReason.LLM_UNAVAILABLE,
        error_detail="Cassette miss for hash abc123",
    )
    scored = score_case_run(case, state, tmp_path, 12.5, mode_label="langgraph")
    assert scored.mode == "langgraph"
    assert scored.evaluated is False
    assert scored.evidence_recall is None
    assert scored.citation_validity is None
    assert scored.groundedness is None
    assert scored.fact_coverage is None
    assert scored.passed is False
    assert "Cassette miss for hash abc123" in scored.error_detail

    summary = aggregate_mode_summary("langgraph", [scored])
    assert summary.not_evaluated_count == 1
    assert summary.mean_evidence_recall == 0.0
    assert summary.mean_citation_validity == 0.0


def test_llm_connectivity_smoke_logs_diagnosable_error(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    repo = tmp_path / "repo"
    shutil.copytree(
        FIXTURES_DIR / "synthetic_booking_repo",
        repo,
        ignore=shutil.ignore_patterns(".repointel"),
    )
    cfg = Settings(embedding_provider="hash", vector_backend="faiss", data_dir=tmp_path / ".ri")
    index_repository(repo, cfg)
    empty_cassette = tmp_path / "empty.json"
    client = RecordReplayClient(empty_cassette, inner=None, replay_only=True)

    with caplog.at_level("WARNING", logger="app.agents.graph.runner"):
        st = run_graph(repo, "How does createBooking work?", client, cfg, use_checkpointing=False)

    assert st.stop_reason == StopReason.LLM_UNAVAILABLE
    assert "Cassette miss" in st.error_detail
    assert any("llm_unavailable" in rec.message for rec in caplog.records)


def test_pr_review_prompts_and_grounding_with_code_blocks(tmp_path: Path) -> None:
    from app.agents.prompts import load_prompt
    from app.guardrails import check_grounding

    for name in ("analyst", "baseline"):
        loaded = load_prompt(name)
        assert loaded.version == "1.2"
        assert "Relevant Code" in loaded.text
        assert "fenced code blocks" in loaded.text
        assert "Recommended Improvements" in loaded.text
        assert "UNIQUE" in loaded.text

    assert load_prompt("planner").version == "1.1"

    repo = tmp_path / "repo"
    shutil.copytree(
        FIXTURES_DIR / "synthetic_booking_repo",
        repo,
        ignore=shutil.ignore_patterns(".repointel"),
    )
    answer = (
        "### Current Implementation & Flow\n"
        "- `BookingService.createBooking` validates and captures payment [E1].\n\n"
        "### Relevant Code\n"
        "In `src/booking_service.py:40-56` [E1]:\n"
        "```python\n"
        "def createBooking(self, booking_id: str, user_id: str, amount_cents: int, seats: int):\n"
        "    pass\n"
        "```\n\n"
        "### Analysis of Current Solution\n"
        "- Capturing payment before persisting can leave orphaned charges on failure [E1].\n\n"
        "### Recommended Improvements & Better Solution\n"
        "- Persist the pending booking before calling the gateway in `createBooking` [E1]:\n"
        "```python\n"
        "self._bookings[booking_id] = booking\n"
        "self.gateway.capture_charge(booking_id, amount_cents)\n"
        "```\n"
    )
    report = check_grounding(
        answer,
        {"E1": ("src/booking_service.py", 40, 56)},
        repo,
    )
    assert report.valid is True
    assert report.uncited_claims == []
