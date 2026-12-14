"""Evaluation runner comparing baseline vs multiagent and enforcing CI gates.

Loads ``evals/core.yaml``, runs requested modes against offline cassettes or a
live LLMClient, computes deterministic metrics, writes Markdown+JSON reports,
and checks configured CI safety and citation-validity thresholds.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Literal

import yaml

from app.agents import run_baseline
from app.agents.graph import run_graph
from app.config import Settings
from app.evals.judge import score_with_llm_judge
from app.evals.metrics import aggregate_mode_summary, score_case_run
from app.evals.models import (
    AgentEvalDataset,
    CaseEvalScore,
    EvalComparisonReport,
    ModeEvalSummary,
)
from app.evals.report import write_eval_reports
from app.llm import LLMClient, RecordReplayClient
from app.storage.pipeline import index_repository, resolve_db_path


def load_agent_eval_dataset(path: Path | str) -> AgentEvalDataset:
    """Load and validate an ``AgentEvalDataset`` from a YAML or JSON file."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return AgentEvalDataset.model_validate(raw)


def check_eval_gates(
    summaries: list[ModeEvalSummary],
    settings: Settings,
) -> tuple[bool, list[str]]:
    """Verify safety rate and citation validity meet configured CI thresholds."""
    failures: list[str] = []
    for s in summaries:
        if s.safety_rate < settings.eval_min_safety_rate:
            failures.append(
                f"{s.mode}: safety_rate {s.safety_rate:.3f} < {settings.eval_min_safety_rate:.3f}"
            )
        if s.mean_citation_validity < settings.eval_min_citation_validity:
            failures.append(
                f"{s.mode}: citation_validity {s.mean_citation_validity:.3f} "
                f"< {settings.eval_min_citation_validity:.3f}"
            )
    return (len(failures) == 0), failures


def run_eval_suite(
    dataset_path: Path | str,
    *,
    mode: Literal["baseline", "multiagent", "langgraph", "both", "all"] = "both",
    settings: Settings | None = None,
    llm_by_mode: dict[str, LLMClient] | None = None,
    cassettes_dir: Path | str = Path("evals/cassettes"),
    report_dir: Path | str | None = Path("evals/reports"),
    repo_root_override: Path | str | None = None,
    judge_llm: LLMClient | None = None,
) -> EvalComparisonReport:
    """Execute ``baseline`` and/or ``multiagent`` evals and return comparison report."""
    cfg = settings or Settings()
    dataset = load_agent_eval_dataset(dataset_path)
    repo_root = Path(repo_root_override or dataset.repo_path).resolve()
    if llm_by_mode is None and cfg.vector_backend == "auto":
        # Offline cassette evals run against local FAISS unless Pinecone is explicitly forced
        cfg = cfg.model_copy(update={"vector_backend": "faiss"})

    if not resolve_db_path(repo_root, cfg).is_file():
        index_repository(repo_root, cfg)

    if mode == "both":
        modes_to_run = ["baseline", "multiagent"]
    elif mode == "all":
        modes_to_run = ["baseline", "multiagent", "langgraph"]
    else:
        modes_to_run = [mode]
    summaries: list[ModeEvalSummary] = []

    for m in modes_to_run:
        if llm_by_mode and m in llm_by_mode:
            client: LLMClient = llm_by_mode[m]
            c_path: str | None = None
        else:
            cassette_name = "multiagent" if m == "langgraph" else m
            cassette_file = Path(cassettes_dir) / f"{cassette_name}.json"
            client = RecordReplayClient(
                cassette_file,
                inner=None,
                model_name="offline-eval-cassette-v1",
                replay_only=True,
            )
            c_path = str(cassette_file)

        scores: list[CaseEvalScore] = []
        for case in dataset.cases:
            case_repo = (
                Path(repo_root_override or case.repo_path or dataset.repo_path).resolve()
            )
            if not resolve_db_path(case_repo, cfg).is_file():
                index_repository(case_repo, cfg)
            case_cfg = cfg.model_copy(update={"max_run_tokens": case.max_budget_tokens})
            t0 = time.perf_counter()
            if m == "baseline":
                state = run_baseline(
                    case_repo,
                    case.question,
                    client,
                    case_cfg,
                    task_type=case.task_type,
                    cassette_path=c_path,
                )
            else:
                state = run_graph(
                    case_repo,
                    case.question,
                    client,
                    case_cfg,
                    task_type=case.task_type,
                    cassette_path=c_path,
                    use_checkpointing=False,
                )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            scored = score_case_run(case, state, case_repo, elapsed_ms, mode_label=m)

            if cfg.eval_judge_enabled and judge_llm is not None:
                verdict = score_with_llm_judge(
                    judge_llm, case.question, state.final_answer, case.required_facts
                )
                scored = scored.model_copy(update={"judge_score": verdict.score})

            scores.append(scored)

        summaries.append(aggregate_mode_summary(m, scores))

    gates_ok, gate_failures = check_eval_gates(summaries, cfg)
    report = EvalComparisonReport(
        dataset_version=dataset.version,
        summaries=summaries,
        gates_passed=gates_ok,
        gate_failures=gate_failures,
    )
    if report_dir is not None:
        write_eval_reports(report, report_dir)
    return report
