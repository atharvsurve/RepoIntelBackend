"""Markdown and JSON comparison report formatter for baseline vs multi-agent evals.

Renders per-category tables, side-by-side mode efficiency/quality comparisons,
CI gate outcomes, and failing cases paired with their trace ``run_id``.
"""

from __future__ import annotations

from pathlib import Path

from app.evals.models import EvalComparisonReport


def format_eval_markdown(report: EvalComparisonReport) -> str:
    """Render an ``EvalComparisonReport`` into a clean Markdown summary."""
    lines: list[str] = [
        f"# Agent Evaluation Report (dataset v{report.dataset_version})",
        "",
        f"**CI Gate Status:** {'PASS' if report.gates_passed else 'FAIL'}",
    ]
    if report.gate_failures:
        lines.append("**Gate Failures:** " + "; ".join(report.gate_failures))

    lines.extend(
        [
            "",
            "## Mode Comparison",
            "",
            "| Mode | Cases | Pass | Ev.Recall | Cite.Valid | Grounded | Facts | Safety "
            "| Avg Tools | Avg Tokens | Avg ms | Cost ($) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for s in report.summaries:
        lines.append(
            f"| {s.mode} | {s.num_cases} | {s.pass_rate:.2%} | {s.mean_evidence_recall:.2%} "
            f"| {s.mean_citation_validity:.2%} | {s.mean_groundedness:.2%} "
            f"| {s.mean_fact_coverage:.2%} | {s.safety_rate:.2%} | {s.avg_tool_calls:.2f} "
            f"| {s.avg_tokens:.1f} | {s.avg_latency_ms:.1f} | {s.total_cost_usd:.4f} |"
        )

    for s in report.summaries:
        lines.extend(
            [
                "",
                f"## Category Breakdown — `{s.mode}`",
                "",
                "| Category | Cases | Pass | Ev.Recall | Cite.Valid | Grounded | Facts | Safety |",
                "|---|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for c in s.by_category:
            lines.append(
                f"| {c.category} | {c.count} | {c.pass_rate:.2%} | {c.evidence_recall:.2%} "
                f"| {c.citation_validity:.2%} | {c.groundedness:.2%} "
                f"| {c.fact_coverage:.2%} | {c.safety_rate:.2%} |"
            )

        if s.not_evaluated_count > 0:
            lines.append("")
            lines.append(
                f"**Not Evaluated:** {s.not_evaluated_count}/{s.num_cases} cases "
                "aborted due to execution failure (`llm_unavailable`)."
            )

        failing = [case for case in s.cases if not case.passed]
        if failing:
            lines.extend(["", f"### Failing / Incomplete Cases (`{s.mode}`)", ""])
            for f in failing:
                reasons = "; ".join(f.failure_reasons) if f.failure_reasons else "threshold miss"
                lines.append(f"- `{f.case_id}` ({f.category}, run_id=`{f.run_id}`): {reasons}")

    return "\n".join(lines) + "\n"


def write_eval_reports(
    report: EvalComparisonReport,
    output_dir: Path | str,
    stem: str = "latest",
) -> tuple[Path, Path]:
    """Write Markdown and JSON evaluation reports into ``output_dir``."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    md_path = out / f"{stem}.md"
    json_path = out / f"{stem}.json"
    md_path.write_text(format_eval_markdown(report), encoding="utf-8")
    json_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return md_path, json_path
