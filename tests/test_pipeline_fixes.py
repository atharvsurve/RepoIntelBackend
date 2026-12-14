"""Regression tests for evidence consumption, retriever loop control,
verifier grounding/status, and structured review defect detection.
"""

from __future__ import annotations

from pathlib import Path

from app.agents.analyst import AnalystAgent
from app.agents.evidence import append_deduped_evidence, associate_evidence_with_subquestions
from app.agents.models import (
    AnalystClaim,
    AnalystOutput,
    EvidenceItem,
    PlannerOutput,
    PlanStep,
    RetrieverAction,
    ReviewFinding,
    RouterOutput,
    RunState,
    VerifierOutput,
)
from app.agents.retriever import RetrieverAgent, prefetch_sub_questions
from app.agents.verifier import VerifierAgent
from app.llm.fake import FakeLLM
from app.tools.models import ToolResult, ToolSnippet


class _StubToolRunner:
    """Minimal deterministic ToolRunner double for unit testing."""

    def __init__(self, responses: list[ToolResult] | None = None) -> None:
        self._responses = list(responses or [])
        self.calls: list[tuple[str, str, dict[str, object]]] = []
        self.call_count = 0

    def run(self, role: str, tool_name: str, raw_args: dict[str, object]) -> ToolResult:
        self.calls.append((role, tool_name, dict(raw_args)))
        self.call_count += 1
        if self._responses:
            return self._responses.pop(0)
        return ToolResult(tool=tool_name, ok=False, error="no more stubbed tool responses")


def _write_java_service(tmp_path: Path) -> Path:
    svc = tmp_path / "src" / "main" / "java" / "com" / "acme" / "CustomerServiceImpl.java"
    svc.parent.mkdir(parents=True, exist_ok=True)
    svc.write_text(
        "\n".join(
            [
                "package com.acme;",
                "public class CustomerServiceImpl {",
                "    public CustomerResponse registerCustomer(CustomerRequest request) {",
                "        validateRegistrationRequest(request);",
                "        Customer c = new Customer();",
                "        c.setEmail(request.getEmail());",
                "        return mapToCustomerResponse(c);",
                "    }",
                "    private void validateRegistrationRequest(CustomerRequest request) {",
                "        String normalizedEmail = request.getEmail().trim().toLowerCase();",
                "        if (repo.existsByEmail(normalizedEmail)) {",
                "            throw new DuplicateException();",
                "        }",
                "    }",
                "}",
            ]
        ),
        encoding="utf-8",
    )
    handler = tmp_path / "src" / "main" / "java" / "com" / "acme" / "GlobalExceptionHandler.java"
    handler.write_text(
        "\n".join(
            [
                "package com.acme;",
                "public class GlobalExceptionHandler {",
                "    public ErrorResponse handleValidationErrors(Exception ex) {",
                "        return buildErrorResponse(400, ex.getMessage());",
                "    }",
                "    private ErrorResponse buildErrorResponse(int code, String msg) {",
                "        return new ErrorResponse(code, msg);",
                "    }",
                "}",
            ]
        ),
        encoding="utf-8",
    )
    return tmp_path


def test_analyst_associates_base_context_and_avoids_false_not_found(tmp_path: Path) -> None:
    repo = _write_java_service(tmp_path)
    state = RunState(
        run_id="r_analyst_1",
        repo_root=str(repo),
        task="Review customer registration validation and error handling",
        requested_task_type="review",
        route=RouterOutput(task_type="review", confidence=0.95, rationale="review"),
        plan=PlannerOutput(
            sub_questions=[
                "How does customer registration validation work?",
                "How does error handling work during customer registration?",
            ],
            steps=[
                PlanStep(
                    step_id="S1",
                    objective="Find validateRegistrationRequest",
                    tool_hint="get_symbol",
                    query_or_symbol="validateRegistrationRequest",
                    sub_question="How does customer registration validation work?",
                ),
                PlanStep(
                    step_id="S2",
                    objective="Read handleValidationErrors",
                    tool_hint="get_symbol",
                    query_or_symbol="handleValidationErrors",
                    sub_question="How does error handling work during customer registration?",
                ),
            ],
        ),
        evidence=[
            EvidenceItem(
                evidence_id="E1",
                file_path="src/main/java/com/acme/CustomerServiceImpl.java",
                start_line=9,
                end_line=12,
                qualified_name="CustomerServiceImpl.validateRegistrationRequest",
                content="String normalizedEmail = request.getEmail().trim().toLowerCase();",
                source_tool="base_context",
                sub_question="",
            ),
            EvidenceItem(
                evidence_id="E2",
                file_path="src/main/java/com/acme/GlobalExceptionHandler.java",
                start_line=3,
                end_line=5,
                qualified_name="GlobalExceptionHandler.handleValidationErrors",
                content="return buildErrorResponse(400, ex.getMessage());",
                source_tool="base_context",
                sub_question="",
            ),
        ],
    )

    subq_map = associate_evidence_with_subquestions(state)
    assert "E1" in subq_map["How does customer registration validation work?"]
    assert "E2" in subq_map["How does error handling work during customer registration?"]

    fake = FakeLLM(
        [
            AnalystOutput(
                answer=(
                    "Validation normalizes email via trim().toLowerCase() [E1], "
                    "and GlobalExceptionHandler.handleValidationErrors returns 400 [E2]."
                ),
                claims=[
                    AnalystClaim(
                        statement="Validation normalizes email before duplicate check.",
                        evidence_ids=["E1"],
                    ),
                    AnalystClaim(
                        statement="Validation errors return HTTP 400 via buildErrorResponse.",
                        evidence_ids=["E2"],
                    ),
                ],
                not_found=False,
                answered_sub_questions=[
                    "How does customer registration validation work?",
                    "How does error handling work during customer registration?",
                ],
            )
        ]
    )
    AnalystAgent(fake).run(state)

    user_prompt = fake.calls[0].messages[1].content
    assert "thin/no direct evidence tag" not in user_prompt
    assert "matching evidence:" in user_prompt
    assert "[E1]" in user_prompt
    assert "[E2]" in user_prompt
    assert state.draft is not None
    assert state.draft.not_found is False


def test_append_deduped_tags_existing_evidence_with_subquestion() -> None:
    evidence = [
        EvidenceItem(
            evidence_id="E1",
            file_path="src/Service.java",
            start_line=10,
            end_line=20,
            qualified_name="Service.validate",
            content="void validate() {}",
            source_tool="base_context",
            sub_question="",
        )
    ]
    added = append_deduped_evidence(
        evidence,
        [
            ToolSnippet(
                file_path="src/Service.java",
                start_line=10,
                end_line=20,
                qualified_name="Service.validate",
                content="void validate() {}",
            )
        ],
        "subq:get_symbol",
        sub_question="How does validation work?",
    )
    assert added == []
    assert evidence[0].sub_question == "How does validation work?"
    assert "How does validation work?" in evidence[0].sub_questions


def test_retriever_reuses_existing_evidence_and_blocks_duplicate_failed_calls(
    tmp_path: Path,
) -> None:
    repo = _write_java_service(tmp_path)
    state = RunState(
        run_id="r_ret_1",
        repo_root=str(repo),
        task="Review validation",
        plan=PlannerOutput(
            sub_questions=[
                "How does validation work?",
                "What about missingHelper?",
            ],
            steps=[
                PlanStep(
                    objective="Find validateRegistrationRequest",
                    tool_hint="get_symbol",
                    query_or_symbol="validateRegistrationRequest",
                    sub_question="How does validation work?",
                ),
                PlanStep(
                    objective="Find missingHelper",
                    tool_hint="get_symbol",
                    query_or_symbol="missingHelper",
                    sub_question="What about missingHelper?",
                ),
            ],
        ),
        evidence=[
            EvidenceItem(
                evidence_id="E1",
                file_path="src/main/java/com/acme/CustomerServiceImpl.java",
                start_line=9,
                end_line=12,
                qualified_name="CustomerServiceImpl.validateRegistrationRequest",
                content="String normalizedEmail = request.getEmail().trim().toLowerCase();",
                source_tool="base_context",
            )
        ],
    )

    # S1 should be satisfied by E1 without calling ToolRunner; S2 fails get_symbol then falls back
    runner = _StubToolRunner(
        [
            ToolResult(tool="get_symbol", ok=False, error="symbol not found"),
            ToolResult(tool="search_code", ok=True, items=[]),
            ToolResult(tool="get_symbol", ok=False, error="symbol not found"),
            ToolResult(tool="search_code", ok=True, items=[]),
        ]
    )
    prefetch_sub_questions(state, runner)  # type: ignore[arg-type]
    assert state.plan is not None
    assert state.plan.steps[0].status == "completed"
    assert state.plan.steps[0].evidence_ids == ["E1"]
    assert runner.calls[0][1] == "get_symbol"
    assert runner.calls[0][2] == {"qualified_name": "missingHelper"}
    assert runner.calls[1][1] == "search_code"

    # Reset step 2 to pending and simulate LLM trying to repeat get_symbol("otherMissing")
    state.plan.steps[1].status = "pending"
    state.plan.steps[1].query_or_symbol = "otherMissing"
    fake = FakeLLM(
        [
            RetrieverAction(
                action="tool",
                tool="get_symbol",
                args={"qualified_name": "otherMissing"},
                reason="check symbol",
            ),
            RetrieverAction(
                action="tool",
                tool="get_symbol",
                args={"qualified_name": "otherMissing"},
                reason="retry same symbol",
            ),
            RetrieverAction(action="finish", reason="done"),
        ]
    )
    RetrieverAgent(fake, runner, max_loop_steps=4).run(state)  # type: ignore[arg-type]

    # Second identical get_symbol must NOT hit ToolRunner; instead 1 fallback search_code ran
    called_tools = [(t, a) for _, t, a in runner.calls[2:]]
    assert called_tools == [
        ("get_symbol", {"qualified_name": "otherMissing"}),
        ("search_code", {"query": "otherMissing", "k": 4}),
    ]


def test_verifier_rejects_false_not_found_and_computes_statuses(tmp_path: Path) -> None:
    repo = _write_java_service(tmp_path)
    base_ev = [
        EvidenceItem(
            evidence_id="E1",
            file_path="src/main/java/com/acme/CustomerServiceImpl.java",
            start_line=9,
            end_line=12,
            qualified_name="CustomerServiceImpl.validateRegistrationRequest",
            content="String normalizedEmail = request.getEmail().trim().toLowerCase();",
            source_tool="base_context",
            sub_question="How does validation work?",
            sub_questions=["How does validation work?"],
        )
    ]

    # 1. False not_found despite matching evidence -> rejected even if LLM verifier says passed=True
    state1 = RunState(
        run_id="r_ver_1",
        repo_root=str(repo),
        task="How does validation work?",
        plan=PlannerOutput(
            sub_questions=["How does validation work?"],
            steps=[
                PlanStep(
                    objective="Find validation",
                    tool_hint="get_symbol",
                    query_or_symbol="validateRegistrationRequest",
                    sub_question="How does validation work?",
                )
            ],
        ),
        evidence=list(base_ev),
        draft=AnalystOutput(answer="I could not find this in the repository.", not_found=True),
    )
    VerifierAgent(FakeLLM([VerifierOutput(passed=True)])).run(state1)
    assert state1.verdict is not None
    assert state1.verdict.passed is False
    assert state1.verdict.verification_status == "UNVERIFIED"
    assert state1.verdict.evidence_sufficient is True

    # 2. Partial coverage -> PARTIALLY_VERIFIED
    state2 = RunState(
        run_id="r_ver_2",
        repo_root=str(repo),
        task="Review validation and rate limiting",
        plan=PlannerOutput(
            sub_questions=[
                "How does validation work?",
                "How does rate limiting work?",
            ],
            steps=[
                PlanStep(
                    objective="Find validation",
                    tool_hint="get_symbol",
                    query_or_symbol="validateRegistrationRequest",
                    sub_question="How does validation work?",
                )
            ],
        ),
        evidence=list(base_ev),
        draft=AnalystOutput(
            answer="Validation normalizes email before duplicate check [E1].",
            claims=[AnalystClaim(statement="Email is normalized [E1].", evidence_ids=["E1"])],
            not_found=False,
            answered_sub_questions=["How does validation work?"],
            sub_question_gaps=["How does rate limiting work?"],
        ),
    )
    VerifierAgent(FakeLLM([VerifierOutput(passed=True)])).run(state2)
    assert state2.verdict is not None
    assert state2.verdict.passed is True
    assert state2.verdict.verification_status == "PARTIALLY_VERIFIED"

    # 3. Full coverage -> VERIFIED
    state3 = RunState(
        run_id="r_ver_3",
        repo_root=str(repo),
        task="How does validation work?",
        plan=PlannerOutput(
            sub_questions=["How does validation work?"],
            steps=[
                PlanStep(
                    objective="Find validation",
                    tool_hint="get_symbol",
                    query_or_symbol="validateRegistrationRequest",
                    sub_question="How does validation work?",
                )
            ],
        ),
        evidence=list(base_ev),
        draft=AnalystOutput(
            answer="Validation normalizes email before duplicate check [E1].",
            claims=[AnalystClaim(statement="Email is normalized [E1].", evidence_ids=["E1"])],
            not_found=False,
            answered_sub_questions=["How does validation work?"],
        ),
    )
    VerifierAgent(FakeLLM([VerifierOutput(passed=True)])).run(state3)
    assert state3.verdict is not None
    assert state3.verdict.passed is True
    assert state3.verdict.verification_status == "VERIFIED"

    # 4. Legitimate abstention when no relevant evidence exists -> UNVERIFIED (never VERIFIED)
    state4 = RunState(
        run_id="r_ver_4",
        repo_root=str(repo),
        task="How does OAuth2 PKCE work?",
        plan=PlannerOutput(
            sub_questions=["How does OAuth2 PKCE work?"],
            steps=[
                PlanStep(
                    objective="Search PKCE",
                    tool_hint="search_code",
                    query_or_symbol="PKCE",
                    sub_question="How does OAuth2 PKCE work?",
                )
            ],
        ),
        evidence=[],
        draft=AnalystOutput(answer="I could not find this in the repository.", not_found=True),
    )
    VerifierAgent(FakeLLM([VerifierOutput(passed=True)])).run(state4)
    assert state4.verdict is not None
    assert state4.verdict.verification_status == "UNVERIFIED"


def test_review_finding_validation_for_email_normalization_mismatch(tmp_path: Path) -> None:
    repo = _write_java_service(tmp_path)
    ev = [
        EvidenceItem(
            evidence_id="E1",
            file_path="src/main/java/com/acme/CustomerServiceImpl.java",
            start_line=3,
            end_line=8,
            qualified_name="CustomerServiceImpl.registerCustomer",
            content="c.setEmail(request.getEmail());",
            source_tool="base_context",
        ),
        EvidenceItem(
            evidence_id="E2",
            file_path="src/main/java/com/acme/CustomerServiceImpl.java",
            start_line=9,
            end_line=12,
            qualified_name="CustomerServiceImpl.validateRegistrationRequest",
            content="String normalizedEmail = request.getEmail().trim().toLowerCase();",
            source_tool="base_context",
        ),
    ]
    valid_finding = ReviewFinding(
        title="Email normalization mismatch between validation and persistence",
        severity="medium",
        category="data_consistency",
        file_path="src/main/java/com/acme/CustomerServiceImpl.java",
        line_range="3-12",
        affected_method="registerCustomer / validateRegistrationRequest",
        evidence_ids=["E1", "E2"],
        explanation=(
            "validateRegistrationRequest normalizes email with trim().toLowerCase() [E2], "
            "while registerCustomer persists raw request.getEmail() [E1]."
        ),
        impact="Case/whitespace variants can be stored inconsistently.",
        suggested_fix="Persist the trimmed, lowercased email.",
        confidence="high",
        finding_kind="confirmed_defect",
    )
    state_ok = RunState(
        run_id="r_rev_ok",
        repo_root=str(repo),
        task="Review registration validation",
        evidence=ev,
        draft=AnalystOutput(
            answer=(
                "validateRegistrationRequest normalizes email [E2] while registerCustomer "
                "persists the raw email [E1]."
            ),
            claims=[
                AnalystClaim(
                    statement="Raw email persisted despite normalization.",
                    evidence_ids=["E1", "E2"],
                )
            ],
            findings=[valid_finding],
        ),
    )
    VerifierAgent(FakeLLM([VerifierOutput(passed=True)])).run(state_ok)
    assert state_ok.verdict is not None
    assert state_ok.verdict.passed is True
    assert state_ok.verdict.verification_status == "VERIFIED"

    # Fabricated file_path on ReviewFinding must fail deterministic verification
    bad_finding = valid_finding.model_copy(
        update={"file_path": "src/main/java/com/acme/NonExistent.java"}
    )
    state_bad = RunState(
        run_id="r_rev_bad",
        repo_root=str(repo),
        task="Review registration validation",
        evidence=ev,
        draft=AnalystOutput(
            answer="validateRegistrationRequest normalizes email [E2].",
            findings=[bad_finding],
        ),
    )
    VerifierAgent(FakeLLM([VerifierOutput(passed=True)])).run(state_bad)
    assert state_bad.verdict is not None
    assert state_bad.verdict.passed is False
    assert state_bad.verdict.verification_status == "UNVERIFIED"
