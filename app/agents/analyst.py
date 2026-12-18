"""AnalystAgent: synthesizes an evidence-cited answer or review without tools.

Sees ONLY the curated evidence pack (ordered with stable instructions first,
untrusted <repo_data> evidence in the middle, and the question restated last).
"""

from __future__ import annotations

from app.agents.evidence import (
    associate_evidence_with_subquestions,
    format_evidence_block,
    run_agent_llm_call,
)
from app.agents.models import AnalystOutput, RunState
from app.agents.prompts import load_prompt
from app.context.tokens import TokenCounter
from app.llm import LLMClient, LLMMessage
from app.observability import RunTracer


class AnalystAgent:
    """Drafts an answer or code review strictly grounded in [Ek] evidence items."""

    def __init__(
        self,
        llm: LLMClient,
        *,
        counter: TokenCounter | None = None,
        tracer: RunTracer | None = None,
        temperature: float = 0.0,
        evidence_token_cap: int = 4500,
    ) -> None:
        self.llm = llm
        self.counter = counter or TokenCounter()
        self.tracer = tracer
        self.temperature = temperature
        self.evidence_token_cap = evidence_token_cap
        self.prompt = load_prompt("analyst")

    def run(self, state: RunState) -> RunState:
        """Draft ``state.draft`` citing evidence IDs, shrinking context to fit run budget."""
        remaining = max(0, state.token_budget - state.total_tokens)
        prompt_overhead = self.counter.count(self.prompt.text) + self.counter.count(state.task) + 80
        max_out = min(4500, max(600, int(remaining * 0.65)))
        headroom = max(200, int((remaining - prompt_overhead - max_out) * 0.85))
        ev_cap = min(self.evidence_token_cap, headroom)

        ev_block, _ = format_evidence_block(state.evidence, self.counter, ev_cap)
        feedback_section = ""
        if state.verdict is not None and not state.verdict.passed:
            feedback_section = (
                "\n\nVerifier feedback from previous attempt (fix every issue):\n"
                f"{state.verdict.feedback}\n"
                f"Unsupported claims: {state.verdict.unsupported_claims}"
            )

        subq_section = ""
        if state.plan and state.plan.sub_questions:
            subq_map = associate_evidence_with_subquestions(state)
            lines: list[str] = []
            for sq in state.plan.sub_questions:
                matched = subq_map.get(sq, [])
                if matched:
                    refs = ", ".join(f"[{eid}]" for eid in matched[:8])
                    lines.append(f"- {sq} (matching evidence: {refs})")
                else:
                    lines.append(
                        f"- {sq} (inspect all [E1]..[E{len(state.evidence)}] evidence above)"
                    )
            subq_section = "\nSub-questions to answer:\n" + "\n".join(lines)

        task_kind = state.route.task_type if state.route else state.requested_task_type
        low_task = state.task.lower()
        is_concurrency_q = any(
            kw in low_task
            for kw in ("same time", "concurren", "race", "double", "lock", "transaction")
        )
        review_guidance = ""
        if task_kind == "review" or is_concurrency_q:
            review_guidance = (
                "\nReview guidance: Inspect all retrieved methods, entities, repositories, and "
                "callers side-by-side for concrete defects, TOCTOU check-then-act race "
                "conditions (verify whether @Transactional is backed by a DB UNIQUE constraint "
                "or pessimistic locking), normalization/validation mismatches, missing error "
                "handlers, edge cases, and test gaps. Populate `findings` with structured "
                "ReviewFinding items citing [Ek] evidence_ids, and list covered sub-questions "
                "in `answered_sub_questions`."
            )

        user_msg = (
            f"{ev_block}{feedback_section}{subq_section}{review_guidance}\n\n"
            f"Task type: {task_kind}\n"
            f"Question (relying ONLY on the evidence above): {state.task}"
        )
        messages = [
            LLMMessage(role="system", content=self.prompt.text),
            LLMMessage(role="user", content=user_msg),
        ]
        resp = run_agent_llm_call(
            state,
            self.llm,
            self.prompt,
            messages,
            response_model=AnalystOutput,
            max_output_tokens=max_out,
            temperature=self.temperature,
            counter=self.counter,
            tracer=self.tracer,
            agent_name="analyst",
        )
        state.draft = resp.parsed
        return state
