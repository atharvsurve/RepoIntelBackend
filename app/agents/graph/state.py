"""Graph state schema and list reducers layered on top of Pydantic ``RunState``.

Exists so LangGraph nodes return minimal partial state updates while appending
evidence items and scratchpad entries without losing existing items or metadata.
"""

from __future__ import annotations

from typing import Annotated

from app.agents.models import EvidenceItem, RunState


def merge_evidence(
    existing: list[EvidenceItem],
    incoming: list[EvidenceItem],
) -> list[EvidenceItem]:
    """Deduplicated merge by ``evidence_id``, updating existing tags in place."""
    if not incoming:
        return list(existing)
    by_id: dict[str, int] = {}
    out = [item.model_copy(deep=True) for item in existing]
    for idx, item in enumerate(out):
        by_id[item.evidence_id] = idx
    for cand in incoming:
        if cand.evidence_id in by_id:
            out[by_id[cand.evidence_id]] = cand.model_copy(deep=True)
        else:
            by_id[cand.evidence_id] = len(out)
            out.append(cand.model_copy(deep=True))
    return out


def append_str(existing: list[str], incoming: list[str]) -> list[str]:
    """Append new string entries (e.g., scratchpad lines) preserving order."""
    if not incoming:
        return list(existing)
    return [*existing, *incoming]


class GraphState(RunState):
    """LangGraph-compatible ``RunState`` with append/merge reducers on list channels."""

    evidence: Annotated[list[EvidenceItem], merge_evidence] = []
    scratchpad: Annotated[list[str], append_str] = []
    degrade_note: str = ""
    verifier_max_attempts: int = 2
    budget_soft_limit_ratio: float = 0.80


def to_run_state(raw: GraphState | dict[str, object]) -> RunState:
    """Convert final graph state back to a clean ``RunState`` instance."""
    data = raw.model_dump() if isinstance(raw, GraphState) else dict(raw)
    for extra in ("degrade_note", "verifier_max_attempts", "budget_soft_limit_ratio"):
        data.pop(extra, None)
    return RunState.model_validate(data)
