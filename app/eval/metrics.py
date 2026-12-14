"""Recall@K, Precision@K, and Mean Reciprocal Rank (MRR) evaluation harness."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from app.eval.models import EvalCase, EvalCaseResult, EvalReport
from app.models.retrieval import SearchHit

RetrieverFn = Callable[[str, int], list[SearchHit]]


def load_eval_dataset(path: Path | str) -> list[EvalCase]:
    """Load evaluation cases from a JSON file."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return [EvalCase.model_validate(item) for item in raw]


def _dedupe_ranked_files(hits: list[SearchHit], k: int) -> list[str]:
    seen: set[str] = set()
    ranked: list[str] = []
    for hit in hits:
        if hit.file_path not in seen:
            seen.add(hit.file_path)
            ranked.append(hit.file_path)
            if len(ranked) >= k:
                break
    return ranked


def compute_case_metrics(case: EvalCase, hits: list[SearchHit], k: int) -> EvalCaseResult:
    """Compute Recall@K, Precision@K, MRR, and symbol hit for a single query."""
    top_files = _dedupe_ranked_files(hits, k)
    expected = set(case.expected_files)
    matched = [f for f in top_files if f in expected]

    recall = len(matched) / len(expected) if expected else 0.0
    precision = len(matched) / float(k) if k > 0 else 0.0

    rr = 0.0
    for rank, fpath in enumerate(top_files, start=1):
        if fpath in expected:
            rr = 1.0 / rank
            break

    symbol_hit = False
    if case.expected_symbols:
        retrieved_symbols = {
            h.qualified_name for h in hits if h.qualified_name is not None
        }
        for exp_sym in case.expected_symbols:
            if any(rs == exp_sym or rs.endswith(f".{exp_sym}") for rs in retrieved_symbols):
                symbol_hit = True
                break

    return EvalCaseResult(
        case_id=case.id,
        query=case.query,
        category=case.category,
        recall_at_k=round(recall, 4),
        precision_at_k=round(precision, 4),
        mrr=round(rr, 4),
        retrieved_files=top_files,
        expected_files=case.expected_files,
        symbol_hit=symbol_hit,
    )


def evaluate_retriever(
    strategy: str,
    cases: list[EvalCase],
    retriever: RetrieverFn,
    k: int = 5,
    fetch_limit: int = 20,
) -> EvalReport:
    """Run ``retriever`` on all ``cases`` and aggregate Recall@K, Precision@K, and MRR."""
    results: list[EvalCaseResult] = []
    for case in cases:
        hits = retriever(case.query, max(k, fetch_limit))
        results.append(compute_case_metrics(case, hits, k))

    n = len(results)
    mean_recall = sum(r.recall_at_k for r in results) / n if n else 0.0
    mean_precision = sum(r.precision_at_k for r in results) / n if n else 0.0
    mean_mrr = sum(r.mrr for r in results) / n if n else 0.0

    return EvalReport(
        strategy=strategy,
        k=k,
        num_cases=n,
        mean_recall_at_k=round(mean_recall, 4),
        mean_precision_at_k=round(mean_precision, 4),
        mrr=round(mean_mrr, 4),
        cases=results,
    )


def format_comparison_table(reports: list[EvalReport]) -> str:
    """Format side-by-side retrieval evaluation metrics as a readable ASCII table."""
    lines = [
        f"{'Strategy':<18} {'K':>3} {'Cases':>6} {'Recall@K':>10} {'Prec@K':>10} {'MRR':>10}",
        "-" * 62,
    ]
    for r in reports:
        lines.append(
            f"{r.strategy:<18} {r.k:>3} {r.num_cases:>6} "
            f"{r.mean_recall_at_k:>10.4f} {r.mean_precision_at_k:>10.4f} {r.mrr:>10.4f}"
        )
    return "\n".join(lines)
