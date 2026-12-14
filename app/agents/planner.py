"""PlannerAgent: turns the task and repository map into 2-5 concrete retrieval steps.

Sees only the user task and the PageRank repository map (wrapped as untrusted data).
"""

from __future__ import annotations

from app.agents.evidence import run_agent_llm_call
from app.agents.models import PlannerOutput, RunState
from app.agents.prompts import load_prompt
from app.context.tokens import TokenCounter
from app.llm import LLMClient, LLMMessage
from app.observability import RunTracer


class PlannerAgent:
    """Produces a structured multi-step retrieval plan from task + repo map."""

    def __init__(
        self,
        llm: LLMClient,
        *,
        counter: TokenCounter | None = None,
        tracer: RunTracer | None = None,
        temperature: float = 0.0,
    ) -> None:
        self.llm = llm
        self.counter = counter or TokenCounter()
        self.tracer = tracer
        self.temperature = temperature
        self.prompt = load_prompt("planner")

    def run(self, state: RunState) -> RunState:
        """Populate ``state.plan`` using ``state.task`` and ``state.repo_map``."""
        trimmed_map = self.counter.truncate_to_tokens(state.repo_map, 900)
        task_kind = state.route.task_type if state.route else state.requested_task_type
        messages = [
            LLMMessage(role="system", content=self.prompt.text),
            LLMMessage(
                role="user",
                content=(
                    "<repo_data label='UNTRUSTED_REPO_MAP'>\n"
                    f"{trimmed_map}\n"
                    "</repo_data>\n\n"
                    f"Task type: {task_kind}\n"
                    f"Question: {state.task}"
                ),
            ),
        ]
        resp = run_agent_llm_call(
            state,
            self.llm,
            self.prompt,
            messages,
            response_model=PlannerOutput,
            max_output_tokens=900,
            temperature=self.temperature,
            counter=self.counter,
            tracer=self.tracer,
            agent_name="planner",
        )
        plan: PlannerOutput = resp.parsed
        if not plan.sub_questions:
            inferred = list(
                dict.fromkeys(s.sub_question for s in plan.steps if s.sub_question.strip())
            )
            if not inferred and " and " in state.task.lower():
                parts = [p.strip(" ?.") for p in state.task.split(" and ") if p.strip()]
                inferred = parts[:4]
            if not inferred:
                inferred = [state.task]
            plan = plan.model_copy(update={"sub_questions": inferred})
        state.plan = plan
        return state
