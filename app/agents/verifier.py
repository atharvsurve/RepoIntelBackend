"""VerifierAgent: verifies every drafted claim against evidence and disk spans.

Combines an LLM verification pass with deterministic ``check_grounding()`` so
fabricated [Ek] IDs, invalid line numbers, or uncited claims always trigger retry.
"""

from __future__ import annotations

from app.agents.evidence import (
    associate_evidence_with_subquestions,
    format_evidence_block,
    run_agent_llm_call,
)
from app.agents.models import RunState, VerificationStatus, VerifierOutput
from app.agents.prompts import load_prompt
from app.context.tokens import TokenCounter
from app.guardrails import check_grounding
from app.llm import LLMClient, LLMMessage
from app.observability import RunTracer


class VerifierAgent:
    """Audits ``state.draft`` against ``state.evidence`` and deterministic citations."""

    def __init__(
        self,
        llm: LLMClient,
        *,
        counter: TokenCounter | None = None,
        tracer: RunTracer | None = None,
        temperature: float = 0.0,
        evidence_token_cap: int = 3200,
    ) -> None:
        self.llm = llm
        self.counter = counter or TokenCounter()
        self.tracer = tracer
        self.temperature = temperature
        self.evidence_token_cap = evidence_token_cap
        self.prompt = load_prompt("verifier")

    def run(self, state: RunState) -> RunState:
        """Check ``state.draft`` via LLM Verifier and deterministic grounding guardrails."""
        if state.draft is None:
            state.verdict = VerifierOutput(
                passed=False,
                unsupported_claims=["No draft produced"],
                feedback="Produce a grounded draft citing [Ek] IDs.",
            )
            return state

        ev_locs = {
            ev.evidence_id: (ev.file_path, ev.start_line, ev.end_line) for ev in state.evidence
        }
        grounding = check_grounding(
            state.draft.answer,
            ev_locs,
            state.repo_root,
            tracer=self.tracer,
        )
        state.grounding_report = grounding

        claims_text = "\n".join(
            f"- {c.statement} (cites: {c.evidence_ids})" for c in state.draft.claims
        )
        findings_text = "\n".join(
            f"- [{f.finding_kind}/{f.severity}] {f.title} "
            f"({f.file_path}:{f.line_range}, cites: {f.evidence_ids})"
            for f in state.draft.findings
        )
        remaining = max(0, state.token_budget - state.total_tokens)
        overhead = (
            self.counter.count(self.prompt.text)
            + self.counter.count(state.draft.answer)
            + self.counter.count(claims_text)
            + self.counter.count(findings_text)
            + 80
        )
        max_out = min(400, max(160, remaining // 4))
        ev_cap = min(
            self.evidence_token_cap,
            max(200, int((remaining - overhead - max_out) * 0.85)),
        )
        ev_block, _ = format_evidence_block(state.evidence, self.counter, ev_cap)
        subq_block = ""
        if state.plan and state.plan.sub_questions:
            subq_block = "\nSub-questions:\n- " + "\n- ".join(state.plan.sub_questions)
        messages = [
            LLMMessage(role="system", content=self.prompt.text),
            LLMMessage(
                role="user",
                content=(
                    f"{ev_block}{subq_block}\n\n"
                    f"Draft answer (not_found={state.draft.not_found}):\n{state.draft.answer}\n\n"
                    f"Structured claims:\n{claims_text or '(none)'}\n\n"
                    f"Review findings:\n{findings_text or '(none)'}"
                ),
            ),
        ]
        resp = run_agent_llm_call(
            state,
            self.llm,
            self.prompt,
            messages,
            response_model=VerifierOutput,
            max_output_tokens=max_out,
            temperature=self.temperature,
            counter=self.counter,
            tracer=self.tracer,
            agent_name="verifier",
        )
        llm_verdict: VerifierOutput = resp.parsed
        state.verifier_attempts += 1

        # Deterministic checks A-E:
        det_issues: list[str] = []
        det_unsup: list[str] = []

        # Check A1: GroundingReport (span validity, known [Ek], uncited claims)
        if not grounding.valid:
            if grounding.missing_evidence_ids:
                det_issues.append(f"Unknown evidence IDs: {grounding.missing_evidence_ids}")
            if grounding.invalid_locations:
                det_issues.append(f"Invalid file/line spans: {grounding.invalid_locations}")
            if grounding.uncited_claims:
                det_issues.append(f"Uncited claims: {grounding.uncited_claims}")
                det_unsup.extend(grounding.uncited_claims)

        # Check A2: Substantive answer must have >= 1 verified [Ek] citation
        # (counting inline [Ek] in answer OR valid evidence_ids on claims/findings)
        ev_by_id = {ev.evidence_id: ev for ev in state.evidence}
        structured_cited = sum(
            1
            for c in state.draft.claims
            if c.evidence_ids and all(eid in ev_by_id for eid in c.evidence_ids)
        ) + sum(
            1
            for f in state.draft.findings
            if f.evidence_ids and all(eid in ev_by_id for eid in f.evidence_ids)
        )
        if not state.draft.not_found and (grounding.verified_citations + structured_cited) == 0:
            msg = "Substantive answer has 0 verified [Ek] citations"
            det_issues.append(msg)
            det_unsup.append(msg)

        # Check A3: Structured claims and ReviewFindings must cite valid [Ek] & matching file_path
        for claim in state.draft.claims:
            bad_ids = [eid for eid in claim.evidence_ids if eid not in ev_by_id]
            if not claim.evidence_ids or bad_ids:
                msg = (
                    f"Claim has missing/invalid evidence_ids {bad_ids or '[]'}: "
                    f"{claim.statement[:80]}"
                )
                det_issues.append(msg)
                det_unsup.append(msg)
        for finding in state.draft.findings:
            bad_ids = [eid for eid in finding.evidence_ids if eid not in ev_by_id]
            if not finding.evidence_ids or bad_ids:
                msg = (
                    f"Finding '{finding.title}' has missing/invalid "
                    f"evidence_ids {bad_ids or '[]'}"
                )
                det_issues.append(msg)
                det_unsup.append(msg)
            elif finding.file_path:
                norm_fp = finding.file_path.replace("\\", "/").lower()
                cited_fps = [
                    ev_by_id[eid].file_path.replace("\\", "/").lower()
                    for eid in finding.evidence_ids
                ]
                if not any(norm_fp in cfp or cfp.endswith(norm_fp) for cfp in cited_fps):
                    msg = (
                        f"Finding '{finding.title}' file_path '{finding.file_path}' "
                        f"does not match cited evidence {cited_fps}"
                    )
                    det_issues.append(msg)
                    det_unsup.append(msg)

        # Check B: Sub-question coverage
        subq_map = associate_evidence_with_subquestions(state)
        all_subqs = list(state.plan.sub_questions) if state.plan else []
        gaps_lower = {g.strip().lower() for g in state.draft.sub_question_gaps if g.strip()}
        explicit_answered = {
            a.strip().lower() for a in state.draft.answered_sub_questions if a.strip()
        }
        answered_subqs: list[str] = []
        unanswered_subqs: list[str] = []
        if state.draft.not_found:
            unanswered_subqs = list(all_subqs)
        else:
            for sq in all_subqs:
                sq_low = sq.strip().lower()
                if sq_low in gaps_lower:
                    unanswered_subqs.append(sq)
                elif explicit_answered:
                    if sq_low in explicit_answered:
                        answered_subqs.append(sq)
                    else:
                        unanswered_subqs.append(sq)
                elif subq_map.get(sq):
                    answered_subqs.append(sq)
                else:
                    unanswered_subqs.append(sq)

        # Check C & D: Evidence sufficiency & abstention validation
        relevant_ev_ids = sorted({eid for ids in subq_map.values() for eid in ids})
        if not relevant_ev_ids and not all_subqs:
            relevant_ev_ids = [ev.evidence_id for ev in state.evidence]
        evidence_sufficient = bool(relevant_ev_ids)

        if state.draft.not_found and relevant_ev_ids:
            refs = ", ".join(f"[{eid}]" for eid in relevant_ev_ids[:8])
            msg = (
                f"Draft claimed not_found despite relevant evidence in {refs}. "
                "Synthesize the answer from these [Ek] items."
            )
            det_issues.append(msg)
            det_unsup.append("False not_found despite relevant evidence")

        # Check E: Compute final passed + verification_status
        combined_unsup = list(dict.fromkeys([*llm_verdict.unsupported_claims, *det_unsup]))
        combined_fb = "; ".join(filter(None, [llm_verdict.feedback, *det_issues]))

        if det_issues or not llm_verdict.passed:
            status: VerificationStatus = "UNVERIFIED"
            passed = False
        elif state.draft.not_found:
            # Legitimate abstention when no relevant evidence exists: never VERIFIED
            status = "UNVERIFIED"
            passed = True
        elif unanswered_subqs:
            status = "PARTIALLY_VERIFIED"
            passed = True
        else:
            status = "VERIFIED"
            passed = True

        state.verdict = VerifierOutput(
            passed=passed,
            verification_status=status,
            unsupported_claims=combined_unsup,
            answered_sub_questions=answered_subqs,
            unanswered_sub_questions=unanswered_subqs,
            evidence_sufficient=evidence_sufficient,
            feedback=combined_fb,
        )
        state.verification_status = status
        return state
