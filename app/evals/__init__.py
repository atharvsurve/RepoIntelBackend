"""Phase 4 agent evaluation suite, deterministic metrics, and offline cassettes."""

from app.evals.cassettes_builder import CassetteStubLLM, record_offline_cassettes
from app.evals.judge import JUDGE_PROMPT_VERSION, JudgeVerdict, score_with_llm_judge
from app.evals.metrics import aggregate_mode_summary, score_case_run
from app.evals.models import (
    AgentEvalCase,
    AgentEvalDataset,
    CaseEvalScore,
    CategoryMetrics,
    EvalComparisonReport,
    ModeEvalSummary,
)
from app.evals.report import format_eval_markdown, write_eval_reports
from app.evals.runner import check_eval_gates, load_agent_eval_dataset, run_eval_suite

__all__ = [
    "AgentEvalCase",
    "AgentEvalDataset",
    "CaseEvalScore",
    "CassetteStubLLM",
    "CategoryMetrics",
    "EvalComparisonReport",
    "JUDGE_PROMPT_VERSION",
    "JudgeVerdict",
    "ModeEvalSummary",
    "aggregate_mode_summary",
    "check_eval_gates",
    "format_eval_markdown",
    "load_agent_eval_dataset",
    "record_offline_cassettes",
    "run_eval_suite",
    "score_case_run",
    "score_with_llm_judge",
    "write_eval_reports",
]
