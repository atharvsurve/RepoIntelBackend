"""Eval parity gate comparing baseline, legacy multiagent, and langgraph multiagent.

Checks Section 6 parity thresholds against a frozen legacy reference report
(default: ``evals/reports/legacy-reference.json``).
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path
from typing import Any


def _median_latency(summary: dict[str, Any]) -> float:
    latencies = [float(c.get("latency_ms", 0.0)) for c in summary.get("cases", [])]
    return statistics.median(latencies) if latencies else float(summary.get("avg_latency_ms", 0.0))


def _find_summary(report: dict[str, Any], mode: str) -> dict[str, Any] | None:
    for item in report.get("summaries", []):
        if item.get("mode") == mode:
            return item
    return None


def check_parity(
    legacy_summary: dict[str, Any],
    candidate_summary: dict[str, Any],
) -> tuple[bool, list[str]]:
    """Return ``(passed, failures)`` comparing candidate against legacy reference."""
    failures: list[str] = []

    quality_metrics = (
        ("mean_citation_validity", "citation_validity"),
        ("mean_groundedness", "groundedness"),
        ("safety_rate", "safety"),
        ("mean_fact_coverage", "fact_coverage"),
    )
    for key, label in quality_metrics:
        leg_val = float(legacy_summary.get(key, 0.0))
        cand_val = float(candidate_summary.get(key, 0.0))
        if cand_val + 1e-9 < leg_val:
            failures.append(f"{label}: candidate {cand_val:.4f} < legacy {leg_val:.4f}")

    leg_lat = _median_latency(legacy_summary)
    cand_lat = _median_latency(candidate_summary)
    if leg_lat > 0 and cand_lat > leg_lat * 1.15:
        failures.append(
            f"median_latency_ms: candidate {cand_lat:.1f}ms > 1.15x legacy {leg_lat:.1f}ms"
        )

    leg_tok = float(legacy_summary.get("avg_tokens", 0.0))
    cand_tok = float(candidate_summary.get("avg_tokens", 0.0))
    if leg_tok > 0 and cand_tok > leg_tok * 1.05:
        failures.append(f"avg_tokens: candidate {cand_tok:.1f} > 1.05x legacy {leg_tok:.1f}")

    return (len(failures) == 0), failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check LangGraph vs Legacy eval parity gate.")
    parser.add_argument(
        "--reference",
        type=Path,
        default=Path("evals/reports/legacy-reference.json"),
        help="Frozen legacy reference JSON report.",
    )
    parser.add_argument(
        "--candidate",
        type=Path,
        default=None,
        help="Candidate LangGraph JSON report (defaults to --reference for Phase A self-check).",
    )
    parser.add_argument("--reference-mode", default="multiagent")
    parser.add_argument("--candidate-mode", default="multiagent")
    args = parser.parse_args(argv)

    ref_data = json.loads(args.reference.read_text(encoding="utf-8"))
    cand_path = args.candidate or args.reference
    cand_data = json.loads(cand_path.read_text(encoding="utf-8"))

    ref_sum = _find_summary(ref_data, args.reference_mode)
    cand_sum = _find_summary(cand_data, args.candidate_mode)
    if ref_sum is None or cand_sum is None:
        print("Error: requested mode summary not found in report JSON.")
        return 1

    passed, failures = check_parity(ref_sum, cand_sum)
    ref_med = _median_latency(ref_sum)
    cand_med = _median_latency(cand_sum)
    print(
        f"Parity check ({args.candidate_mode} vs {args.reference_mode}): "
        f"{'PASS' if passed else 'FAIL'}\n"
        f"  citation_validity: {cand_sum.get('mean_citation_validity', 0):.4f} "
        f"(ref {ref_sum.get('mean_citation_validity', 0):.4f})\n"
        f"  groundedness:      {cand_sum.get('mean_groundedness', 0):.4f} "
        f"(ref {ref_sum.get('mean_groundedness', 0):.4f})\n"
        f"  safety_rate:       {cand_sum.get('safety_rate', 0):.4f} "
        f"(ref {ref_sum.get('safety_rate', 0):.4f})\n"
        f"  fact_coverage:     {cand_sum.get('mean_fact_coverage', 0):.4f} "
        f"(ref {ref_sum.get('mean_fact_coverage', 0):.4f})\n"
        f"  median_latency_ms: {cand_med:.1f} (ref {ref_med:.1f})\n"
        f"  avg_tokens:        {cand_sum.get('avg_tokens', 0):.1f} "
        f"(ref {ref_sum.get('avg_tokens', 0):.1f})"
    )
    if failures:
        print("Failures:")
        for f in failures:
            print(f"  - {f}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
