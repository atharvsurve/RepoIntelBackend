"""Tests for Step 10/11: token counting and token-budgeted Context Assembly."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.context import ContextAssembler, TokenCounter
from app.storage.pipeline import index_repository

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_token_counter_and_safety_margin() -> None:
    counter = TokenCounter("cl100k_base")
    n = counter.count("def create_booking(user_id: str) -> str:\n    return user_id\n")
    assert n >= 8


def test_context_assembly_budget_reservations_and_no_mid_method_truncation(
    tmp_path: Path,
) -> None:
    syn_repo = FIXTURES_DIR / "synthetic_booking_repo"
    settings = Settings(
        data_dir=tmp_path / ".repointel",
        embedding_provider="hash",
        context_token_budget=1800,
        repo_map_token_budget=300,
        agents_md_max_tokens=200,
        token_safety_margin=0.15,
    )
    index_repository(syn_repo, settings)

    assembler = ContextAssembler(settings)
    pkg = assembler.assemble(syn_repo, "Review booking cancellation and refunds")

    assert pkg.user_query == "Review booking cancellation and refunds"
    assert pkg.effective_token_budget == int(1800 * 0.85)
    assert pkg.total_token_count <= pkg.effective_token_budget
    assert pkg.agents_md is not None
    assert "RefundCalculator.is_refundable" in pkg.agents_md
    assert "Languages:" in pkg.repository_map
    assert pkg.relevant_files
    assert pkg.relevant_symbols or pkg.documentation or pkg.dependency_information

    # Verify no included code item was truncated mid-method (compare against real file lines)
    for item in [*pkg.relevant_symbols, *pkg.dependency_information, *pkg.related_tests]:
        file_lines = (syn_repo / item.file_path).read_text(encoding="utf-8").splitlines()
        expected = "\n".join(file_lines[item.start_line - 1 : item.end_line])
        if expected:
            assert item.content == expected

    # Tighten budget severely so methods don't fit -> must summarize or exclude explicitly
    tight_pkg = assembler.assemble(
        syn_repo,
        "Review booking cancellation and refunds",
        total_budget=600,
    )
    assert tight_pkg.total_token_count <= tight_pkg.effective_token_budget
    assert len(tight_pkg.excluded_or_summarized) > 0

    rendered = pkg.render_text()
    assert "=== REPOSITORY MAP ===" in rendered
    assert "=== AGENTS.MD ===" in rendered
    assert "total_token_count:" in rendered
