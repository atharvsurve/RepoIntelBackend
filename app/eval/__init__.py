"""Evaluation harness for comparing retrieval strategies."""

from app.eval.metrics import (
    compute_case_metrics,
    evaluate_retriever,
    format_comparison_table,
    load_eval_dataset,
)
from app.eval.models import EvalCase, EvalCaseResult, EvalReport

__all__ = [
    "EvalCase",
    "EvalCaseResult",
    "EvalReport",
    "compute_case_metrics",
    "evaluate_retriever",
    "format_comparison_table",
    "load_eval_dataset",
]
