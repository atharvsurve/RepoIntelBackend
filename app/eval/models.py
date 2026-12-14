"""Domain models for retrieval evaluation datasets and benchmark reports."""

from __future__ import annotations

from pydantic import BaseModel, Field


class EvalCase(BaseModel):
    """Single evaluation query with ground-truth relevant files and symbols."""

    id: str
    query: str
    expected_files: list[str] = Field(min_length=1)
    expected_symbols: list[str] = Field(default_factory=list)
    category: str = "general"


class EvalCaseResult(BaseModel):
    """Per-query evaluation metrics at cutoff K."""

    case_id: str
    query: str
    category: str
    recall_at_k: float
    precision_at_k: float
    mrr: float
    retrieved_files: list[str]
    expected_files: list[str]
    symbol_hit: bool = False


class EvalReport(BaseModel):
    """Aggregate evaluation metrics across a dataset for one retrieval strategy."""

    strategy: str
    k: int
    num_cases: int
    mean_recall_at_k: float
    mean_precision_at_k: float
    mrr: float
    cases: list[EvalCaseResult] = Field(default_factory=list)
