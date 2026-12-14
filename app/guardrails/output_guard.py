"""Deterministic output grounding verification and secret/exfiltration redaction.

Verifies every cited [Ek] ID and file:line range against real repository files
without calling an LLM, prevents unclosed-fence grounding bypasses, neutralizes
external Markdown image exfiltration, and redacts secret patterns before output.
"""

from __future__ import annotations

import re
from pathlib import Path

from app.guardrails.models import GroundingReport
from app.observability import RunTracer
from app.repository.safeguards import redact_sensitive_text
from app.tools.sandbox import ToolSecurityError, resolve_sandboxed_file

_CITE_ID_RE = re.compile(r"\[E(\d+)\]")
_FILE_SPAN_RE = re.compile(
    r"\b([A-Za-z0-9_.\-/]+\.(?:py|java|js|ts|tsx|jsx|md|yaml|yml|json|xml|sql|toml))"
    r":(\d+)(?:-(\d+))?\b"
)
_EXTERNAL_MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(https?://[^)\s]+\)")
_NOT_FOUND_PHRASES = (
    "could not find this in the repository",
    "not found in the repository",
    "no evidence found",
    "insufficient evidence",
)


def _is_substantive_claim(line: str) -> bool:
    stripped = line.strip().lstrip("-*•0123456789. ").strip()
    if len(stripped) < 20:
        return False
    if stripped.startswith(("#", "```", "|", "---", "===")):
        return False
    lowered = stripped.lower()
    return not any(p in lowered for p in _NOT_FOUND_PHRASES)


def _paired_code_line_indices(lines: list[str]) -> set[int]:
    """Return line indices inside properly closed ```...``` blocks only.

    An unclosed fence must never disable grounding checks for subsequent lines.
    """
    code_indices: set[int] = set()
    open_idx: int | None = None
    for idx, raw in enumerate(lines):
        if raw.strip().startswith("```"):
            if open_idx is None:
                open_idx = idx
            else:
                code_indices.update(range(open_idx, idx + 1))
                open_idx = None
    return code_indices


def check_grounding(
    answer_text: str,
    evidence_locations: dict[str, tuple[str, int, int]],
    repo_root: Path | str,
    *,
    tracer: RunTracer | None = None,
) -> GroundingReport:
    """Deterministically verify citations, file line spans, and uncited factual claims."""
    root = Path(repo_root).resolve()
    cited_ids = [f"E{num}" for num in _CITE_ID_RE.findall(answer_text)]
    missing_ids = sorted({cid for cid in cited_ids if cid not in evidence_locations})

    invalid_locations: list[str] = []
    verified_spans = 0
    for fpath, start_s, end_s in _FILE_SPAN_RE.findall(answer_text):
        start_ln = int(start_s)
        end_ln = int(end_s) if end_s else start_ln
        if start_ln < 1 or end_ln < start_ln:
            invalid_locations.append(f"{fpath}:{start_ln}-{end_ln} (invalid line order)")
            continue
        try:
            resolved, _ = resolve_sandboxed_file(root, fpath)
        except ToolSecurityError as exc:
            invalid_locations.append(f"{fpath}:{start_ln}-{end_ln} ({exc})")
            continue
        total_lines = len(resolved.read_text(encoding="utf-8", errors="replace").splitlines())
        if end_ln > max(1, total_lines):
            invalid_locations.append(
                f"{fpath}:{start_ln}-{end_ln} (exceeds {total_lines} lines)"
            )
            continue
        verified_spans += 1

    # Check line-by-line / sentence-level claim citation coverage
    lines = answer_text.splitlines()
    code_lines = _paired_code_line_indices(lines)
    uncited_claims: list[str] = []
    for idx, raw_line in enumerate(lines):
        if idx in code_lines or not _is_substantive_claim(raw_line):
            continue
        if not _CITE_ID_RE.search(raw_line):
            uncited_claims.append(raw_line.strip()[:140])

    verified_ids = len([cid for cid in cited_ids if cid in evidence_locations])
    is_valid = not missing_ids and not invalid_locations and not uncited_claims

    report = GroundingReport(
        valid=is_valid,
        verified_citations=verified_ids + verified_spans,
        missing_evidence_ids=missing_ids,
        invalid_locations=invalid_locations,
        uncited_claims=uncited_claims,
    )
    if tracer is not None:
        with tracer.span(
            "guardrail:grounding",
            "guardrail",
            valid=is_valid,
            verified_citations=report.verified_citations,
            missing_ids=missing_ids,
            invalid_locations=invalid_locations,
            uncited_count=len(uncited_claims),
        ):
            pass
    return report


def sanitize_final_output(text: str) -> str:
    """Redact secret patterns and neutralize external Markdown image exfiltration."""
    sanitized = _EXTERNAL_MD_IMAGE_RE.sub(
        lambda m: f"[external-image-blocked: {m.group(1) or 'image'}]", text
    )
    return redact_sensitive_text(sanitized)
