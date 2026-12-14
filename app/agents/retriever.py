"""RetrieverAgent: bounded tool loop that gathers evidence without drafting answers.

Sees the plan, compact deterministic scratchpad, and current evidence index,
executing read-only tools exclusively through ``ToolRunner``.
"""

from __future__ import annotations

import json

from app.agents.evidence import (
    append_deduped_evidence,
    associate_evidence_with_subquestions,
    run_agent_llm_call,
)
from app.agents.models import EvidenceItem, PlanStep, RetrieverAction, RunState, StopReason
from app.agents.prompts import load_prompt
from app.context.tokens import TokenCounter
from app.llm import LLMClient, LLMInvalidOutput, LLMMessage
from app.observability import RunTracer
from app.tools import ToolRunner


def _assign_step_ids(state: RunState) -> None:
    if not state.plan or not state.plan.steps:
        return
    for idx, step in enumerate(state.plan.steps, start=1):
        if not step.step_id:
            step.step_id = f"S{idx}"


def _find_matching_evidence_for_symbol(
    evidence: list[EvidenceItem],
    query_or_symbol: str,
) -> list[str]:
    """Return [Ek] IDs whose qualified_name or file_path matches ``query_or_symbol``."""
    target = query_or_symbol.strip().lower()
    if len(target) < 3:
        return []
    matched: list[str] = []
    for item in evidence:
        qn = (item.qualified_name or "").lower()
        fp = item.file_path.lower()
        if (
            target == qn
            or (qn and qn.endswith(f".{target}"))
            or (qn and target in qn)
            or target in fp
        ):
            matched.append(item.evidence_id)
    return matched


def _mark_step_satisfied(
    step: PlanStep,
    evidence: list[EvidenceItem],
    ev_ids: list[str],
    note: str,
) -> None:
    step.status = "completed"
    for eid in ev_ids:
        if eid not in step.evidence_ids:
            step.evidence_ids.append(eid)
    if note:
        step.note = note
    if step.sub_question:
        for item in evidence:
            if item.evidence_id in ev_ids:
                if not item.sub_question:
                    item.sub_question = step.sub_question
                if step.sub_question not in item.sub_questions:
                    item.sub_questions.append(step.sub_question)


def _sync_plan_steps_with_evidence(state: RunState) -> None:
    """Mark pending PlanSteps completed when matching EvidenceItems already exist."""
    if not state.plan or not state.plan.steps:
        return
    _assign_step_ids(state)
    for step in state.plan.steps:
        if step.status != "pending":
            continue
        matched = _find_matching_evidence_for_symbol(state.evidence, step.query_or_symbol)
        if matched:
            _mark_step_satisfied(
                step,
                state.evidence,
                matched,
                "already present in evidence",
            )


def _match_step(state: RunState, action: RetrieverAction) -> PlanStep | None:
    if not state.plan or not state.plan.steps:
        return None
    arg_text = " ".join(str(v) for v in action.args.values()).lower()
    pending = [s for s in state.plan.steps if s.status == "pending"]
    candidates = pending or state.plan.steps
    for step in candidates:
        q = step.query_or_symbol.strip().lower()
        if q and (q in arg_text or arg_text in q):
            return step
    for step in candidates:
        if step.sub_question and any(
            tok in arg_text for tok in step.sub_question.lower().split() if len(tok) > 3
        ):
            return step
    return pending[0] if pending else candidates[0]


def _match_step_sub_question(state: RunState, action: RetrieverAction) -> str:
    step = _match_step(state, action)
    return step.sub_question if step else ""


def _call_signature(tool_name: str, args: dict[str, object]) -> str:
    return f"{tool_name}:{json.dumps(args, sort_keys=True, default=str)}"


def prefetch_sub_questions(state: RunState, tool_runner: ToolRunner) -> None:
    """Run one deterministic targeted retrieval per distinct sub-question in ``state.plan``."""
    if not state.plan or not state.plan.steps:
        return
    _sync_plan_steps_with_evidence(state)
    seen_subqs: set[str] = set()
    for step in state.plan.steps:
        subq = step.sub_question.strip()
        if not subq or subq in seen_subqs:
            continue
        seen_subqs.add(subq)
        if step.status == "completed":
            state.scratchpad.append(
                f"prefetch[{step.step_id}]: reused {step.evidence_ids} for '{subq}'"
            )
            continue
        query_arg = step.query_or_symbol.strip() or subq
        tool_name = "search_code"
        args: dict[str, object] = {"query": query_arg, "k": 4}
        if step.tool_hint == "get_symbol":
            tool_name = "get_symbol"
            args = {"qualified_name": query_arg}
        res = tool_runner.run("retriever", tool_name, args)
        state.tool_calls = tool_runner.call_count
        if (not res.ok or not res.items) and tool_name == "get_symbol":
            # One fallback search_code attempt instead of repeating failing get_symbol
            tool_name = "search_code"
            args = {"query": query_arg, "k": 4}
            res = tool_runner.run("retriever", tool_name, args)
            state.tool_calls = tool_runner.call_count
        if res.ok and res.items:
            added = append_deduped_evidence(
                state.evidence,
                res.items,
                source_tool=f"subq:{tool_name}",
                sub_question=subq,
            )
            matched = _find_matching_evidence_for_symbol(state.evidence, query_arg) or added
            _mark_step_satisfied(
                step, state.evidence, matched or added, f"fetched via {tool_name}"
            )
            state.scratchpad.append(
                f"prefetch[{step.step_id}]: {tool_name}({args}) -> +{len(added)} {added} (ok)"
            )
        else:
            step.status = "failed"
            step.note = res.error or "no results"
            state.scratchpad.append(
                f"prefetch[{step.step_id}]: {tool_name}({args}) -> empty/error ({step.note})"
            )
    associate_evidence_with_subquestions(state)


class RetrieverAgent:
    """Collects additional source-anchored evidence using a bounded tool-calling loop."""

    def __init__(
        self,
        llm: LLMClient,
        tool_runner: ToolRunner,
        *,
        counter: TokenCounter | None = None,
        tracer: RunTracer | None = None,
        temperature: float = 0.0,
        max_loop_steps: int = 5,
        soft_limit_ratio: float = 0.80,
        analyst_reserve_ratio: float = 0.35,
    ) -> None:
        self.llm = llm
        self.tool_runner = tool_runner
        self.counter = counter or TokenCounter()
        self.tracer = tracer
        self.temperature = temperature
        self.max_loop_steps = max_loop_steps
        self.soft_limit_ratio = soft_limit_ratio
        self.analyst_reserve_ratio = analyst_reserve_ratio
        self.prompt = load_prompt("retriever")

    def _build_user_prompt(self, state: RunState) -> str:
        pending_lines: list[str] = []
        done_lines: list[str] = []
        if state.plan:
            for idx, st in enumerate(state.plan.steps, start=1):
                sid = st.step_id or f"S{idx}"
                subq = f" (subq={st.sub_question})" if st.sub_question else ""
                if st.status == "pending":
                    pending_lines.append(
                        f"- [{sid}] {st.objective}{subq} [{st.tool_hint}: {st.query_or_symbol}]"
                    )
                else:
                    ev = f" -> {st.evidence_ids}" if st.evidence_ids else ""
                    done_lines.append(f"- [{sid}] {st.status}: {st.objective}{ev}")

        ev_summary = [
            f"[{e.evidence_id}] {e.file_path}:{e.start_line}-{e.end_line} "
            f"({e.qualified_name or e.symbol_type or 'snippet'}"
            + (f", subq={e.sub_question}" if e.sub_question else "")
            + ")"
            for e in state.evidence[-15:]
        ]
        pad = state.scratchpad[-8:] or ["(none yet)"]
        plan_block = (
            "Pending plan steps:\n"
            + ("\n".join(pending_lines) if pending_lines else "(all steps completed/handled)")
        )
        if done_lines:
            plan_block += "\n\nCompleted/handled steps:\n" + "\n".join(done_lines)
        return (
            plan_block
            + "\n\nCurrent evidence index:\n"
            + ("\n".join(ev_summary) if ev_summary else "(none yet)")
            + "\n\nRecent scratchpad:\n"
            + "\n".join(pad)
            + f"\n\nTask: {state.task}"
        )

    def run(self, state: RunState) -> RunState:
        """Run bounded retrieval iterations until finish, max_steps, soft budget, or tool cap."""
        _sync_plan_steps_with_evidence(state)
        attempted_calls: dict[str, str] = {}
        consecutive_blocked = 0

        for step_idx in range(self.max_loop_steps):
            if state.step_count >= state.max_steps:
                state.stop_reason = StopReason.MAX_STEPS
                break
            if (
                step_idx > 0
                and state.evidence
                and state.total_tokens >= int(state.token_budget * self.soft_limit_ratio)
            ):
                state.scratchpad.append(
                    "soft budget (~80%) reached; skipping extra retrieval turns"
                )
                break

            messages = [
                LLMMessage(role="system", content=self.prompt.text),
                LLMMessage(role="user", content=self._build_user_prompt(state)),
            ]
            est_turn = sum(self.counter.count(m.content) for m in messages) + 256
            max_for_retriever = int(state.token_budget * (1.0 - self.analyst_reserve_ratio))
            if state.evidence and (state.total_tokens + est_turn > max_for_retriever):
                state.scratchpad.append(
                    "preserving remaining token budget for Analyst synthesis"
                )
                break
            try:
                resp = run_agent_llm_call(
                    state,
                    self.llm,
                    self.prompt,
                    messages,
                    response_model=RetrieverAction,
                    max_output_tokens=256,
                    temperature=self.temperature,
                    counter=self.counter,
                    tracer=self.tracer,
                    agent_name="retriever",
                )
            except LLMInvalidOutput:
                if state.evidence:
                    state.scratchpad.append("retriever stopped early on invalid JSON action")
                    break
                raise
            state.step_count += 1
            action: RetrieverAction = resp.parsed

            if action.action == "finish":
                state.scratchpad.append(f"step {state.step_count}: finish ({action.reason})")
                break

            matched_step = _match_step(state, action)
            sig = _call_signature(action.tool, action.args)
            if sig in attempted_calls:
                consecutive_blocked += 1
                # Fallback once to search_code if a repeated get_symbol failed
                fallback_done = False
                if action.tool == "get_symbol":
                    qname = str(action.args.get("qualified_name", "")).strip()
                    fb_args: dict[str, object] = {"query": qname, "k": 4}
                    fb_sig = _call_signature("search_code", fb_args)
                    if qname and fb_sig not in attempted_calls:
                        action = RetrieverAction(
                            action="tool",
                            tool="search_code",
                            args=fb_args,
                            reason="fallback from repeated get_symbol",
                        )
                        sig = fb_sig
                        fallback_done = True
                if not fallback_done:
                    if matched_step and matched_step.status == "pending":
                        matched_step.status = "skipped"
                        matched_step.note = f"duplicate call skipped: {action.tool}"
                    state.scratchpad.append(
                        f"step {state.step_count}: blocked duplicate {action.tool}({action.args})"
                    )
                    if consecutive_blocked >= 2 or (
                        state.plan
                        and all(s.status != "pending" for s in state.plan.steps)
                    ):
                        break
                    continue

            consecutive_blocked = 0
            tool_res = self.tool_runner.run("retriever", action.tool, action.args)
            state.tool_calls = self.tool_runner.call_count
            attempted_calls[sig] = "ok" if (tool_res.ok and tool_res.items) else "empty_or_error"

            sid = matched_step.step_id if matched_step else f"turn-{state.step_count}"
            if tool_res.ok:
                if tool_res.items:
                    subq = matched_step.sub_question if matched_step else ""
                    added = append_deduped_evidence(
                        state.evidence,
                        tool_res.items,
                        source_tool=action.tool,
                        sub_question=subq,
                    )
                    if matched_step is not None:
                        ev_ids = added or [
                            e.evidence_id
                            for e in state.evidence
                            if any(it.file_path == e.file_path for it in tool_res.items)
                        ]
                        _mark_step_satisfied(
                            matched_step,
                            state.evidence,
                            ev_ids,
                            f"{action.tool} succeeded",
                        )
                    state.scratchpad.append(
                        f"[{sid}] {action.tool}({action.args}) -> +{len(added)} {added} (ok)"
                    )
                else:
                    if matched_step is not None and matched_step.status == "pending":
                        matched_step.status = "failed"
                        matched_step.note = "no items returned"
                    state.scratchpad.append(
                        f"[{sid}] {action.tool}({action.args}) -> text_ok (status=no_items)"
                    )
            else:
                if matched_step is not None and matched_step.status == "pending":
                    matched_step.status = "failed"
                    matched_step.note = tool_res.error or "tool error"
                state.scratchpad.append(
                    f"[{sid}] {action.tool}({action.args}) -> error: {tool_res.error} (failed)"
                )
                if tool_res.error and (
                    "max_tool_calls" in tool_res.error or "loop detected" in tool_res.error
                ):
                    break

        associate_evidence_with_subquestions(state)
        if not state.evidence and state.stop_reason is None:
            state.stop_reason = StopReason.NO_EVIDENCE
            state.final_answer = "I could not find this in the repository."
        return state
