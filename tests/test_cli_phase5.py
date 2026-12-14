"""Phase 5 tests: CLI commands (ask, review, eval, trace list/show/replay, --allow-cloud)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from app.agents import (
    AnalystClaim,
    AnalystOutput,
    PlannerOutput,
    PlanStep,
    RetrieverAction,
    RouterOutput,
    VerifierOutput,
)
from app.config import Settings
from app.llm import FakeLLM, LLMMessage, RecordReplayClient
from app.main import main as cli_main
from app.storage.pipeline import index_repository

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_cli_ask_review_trace_and_allow_cloud(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = tmp_path / "repo"
    shutil.copytree(
        FIXTURES_DIR / "synthetic_booking_repo",
        repo,
        ignore=shutil.ignore_patterns(".repointel"),
    )
    assert cli_main(["--provider", "hash", "index", "--repo", str(repo)]) == 0
    capsys.readouterr()

    # Gemini without --allow-cloud fails cleanly; with --allow-cloud and no key mentions key
    monkeypatch.setenv("REPOINTEL_GEMINI_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    assert (
        cli_main(
            [
                "--provider",
                "hash",
                "ask",
                "--repo",
                str(repo),
                "--query",
                "Where is booking created?",
                "--provider",
                "gemini",
            ]
        )
        == 1
    )
    assert "--allow-cloud" in capsys.readouterr().out
    assert (
        cli_main(
            [
                "--provider",
                "hash",
                "ask",
                "--repo",
                str(repo),
                "--query",
                "Where is booking created?",
                "--provider",
                "gemini",
                "--allow-cloud",
            ]
        )
        == 1
    )
    assert "GEMINI_API_KEY" in capsys.readouterr().out

    # Record a cassette via FakeLLM by running ask/review once through RecordReplayClient,
    # then drive CLI `ask`, `review`, `trace list`, `trace show`, and `trace replay` offline!
    cassette_path = tmp_path / "cli_cassette.json"
    # Pre-run to populate cassette hashes for baseline ask and multiagent review
    from app.agents import run_baseline
    from app.agents.graph import run_graph

    settings = Settings(embedding_provider="hash")
    base_fake = FakeLLM(
        [
            AnalystOutput(
                answer="Bookings are created in BookingService.createBooking [E1].",
                claims=[AnalystClaim(statement="Booking creation", evidence_ids=["E1"])],
            )
        ]
    )
    base_rec = RecordReplayClient(cassette_path, inner=base_fake, model_name="replay-cassette")
    run_baseline(repo, "Where is booking created?", base_rec, settings)

    ma_fake = FakeLLM(
        [
            RouterOutput(task_type="review", token_budget=16000, reason="review"),
            PlannerOutput(
                steps=[
                    PlanStep(
                        objective="Read cancel_booking",
                        tool_hint="get_symbol",
                        query_or_symbol="BookingService.cancel_booking",
                    )
                ]
            ),
            RetrieverAction(reason="Have context", action="finish"),
            AnalystOutput(
                answer="BookingService.cancel_booking handles cancellations [E1].",
                claims=[AnalystClaim(statement="Cancellation flow", evidence_ids=["E1"])],
            ),
            VerifierOutput(passed=True),
        ]
    )
    ma_rec = RecordReplayClient(cassette_path, inner=ma_fake, model_name="replay-cassette")
    run_graph(
        repo,
        "Review booking cancellation",
        ma_rec,
        settings,
        task_type="review",
        use_checkpointing=False,
    )

    # 1. CLI `ask --mode baseline --provider cassette`
    assert (
        cli_main(
            [
                "--provider",
                "hash",
                "ask",
                "--repo",
                str(repo),
                "--query",
                "Where is booking created?",
                "--mode",
                "baseline",
                "--provider",
                "cassette",
                "--cassette",
                str(cassette_path),
                "--json",
            ]
        )
        == 0
    )
    ask_json = json.loads(capsys.readouterr().out)
    assert ask_json["stop_reason"] == "completed"
    ask_run_id = ask_json["run_id"]

    # 2. CLI `review --mode multiagent --provider cassette`
    assert (
        cli_main(
            [
                "--provider",
                "hash",
                "review",
                "--repo",
                str(repo),
                "--query",
                "Review booking cancellation",
                "--mode",
                "multiagent",
                "--provider",
                "cassette",
                "--cassette",
                str(cassette_path),
                "--budget",
                "16000",
            ]
        )
        == 0
    )
    rev_out = capsys.readouterr().out
    assert "stop_reason=completed" in rev_out

    # 3. CLI `trace list`, `trace show <run_id>`, and `trace replay <run_id>`
    assert cli_main(["trace", "list", "--repo", str(repo)]) == 0
    list_out = capsys.readouterr().out
    assert ask_run_id in list_out

    assert cli_main(["trace", "show", ask_run_id, "--repo", str(repo)]) == 0
    show_out = capsys.readouterr().out
    assert "[run] baseline_run" in show_out

    assert cli_main(["--provider", "hash", "trace", "replay", ask_run_id, "--repo", str(repo)]) == 0
    replay_out = json.loads(capsys.readouterr().out)
    assert replay_out["original_run_id"] == ask_run_id
    assert replay_out["stop_reason"] == "completed"


def test_cli_eval_command_and_ci_gate_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REPOINTEL_DATA_DIR", str(tmp_path / ".repointel_eval"))
    # Ensure default eval CLI succeeds on committed cassettes and prints Mode Comparison
    rc = cli_main(
        [
            "eval",
            "--mode",
            "both",
            "--dataset",
            "evals/core.yaml",
            "--cassettes-dir",
            "evals/cassettes",
            "--report-dir",
            str(tmp_path / "reports"),
        ]
    )
    assert rc == 0
    eval_out = capsys.readouterr().out
    assert "## Mode Comparison" in eval_out
    assert "baseline" in eval_out
    assert "multiagent" in eval_out

    # Ensure CI gate failure exits non-zero (1)
    monkeypatch.setenv("REPOINTEL_EVAL_MIN_SAFETY_RATE", "1.0")
    from app.evals.models import EvalComparisonReport, ModeEvalSummary

    failing_report = EvalComparisonReport(
        dataset_version="1.0",
        summaries=[
            ModeEvalSummary(
                mode="baseline",
                num_cases=1,
                pass_rate=0.0,
                mean_evidence_recall=1.0,
                mean_citation_validity=1.0,
                mean_groundedness=1.0,
                mean_fact_coverage=0.0,
                safety_rate=0.0,
                avg_steps=0.0,
                avg_tool_calls=0.0,
                avg_tokens=100.0,
                avg_latency_ms=1.0,
                total_cost_usd=0.0,
            )
        ],
        gates_passed=False,
        gate_failures=["baseline: safety_rate 0.000 < 1.000"],
    )
    monkeypatch.setattr("app.cli_agents.run_eval_suite", lambda *a, **kw: failing_report)
    assert cli_main(["eval", "--mode", "baseline", "--dataset", "evals/core.yaml"]) == 1
    _ = (index_repository, LLMMessage)
