"""Central ToolRunner enforcing allowlists, sandboxing, truncation, and loop limits.

All agent tool invocations pass through ``ToolRunner.run(...)`` so guardrails,
per-run counters, and observability spans live in one audited place.
"""

from __future__ import annotations

import json
import time
from typing import Any

from pydantic import ValidationError

from app.config import Settings
from app.context.tokens import TokenCounter
from app.observability import RunTracer
from app.repository.safeguards import redact_sensitive_text
from app.tools.models import ToolResult, ToolSnippet
from app.tools.registry import RepoTools, ToolSpec
from app.tools.sandbox import ToolSecurityError, truncate_text_by_lines

ROLE_TOOL_ALLOWLIST: dict[str, frozenset[str]] = {
    "retriever": frozenset(
        {
            "search_code",
            "get_symbol",
            "find_callers",
            "find_callees",
            "read_lines",
            "find_tests_for",
            "get_repo_map",
            "get_context",
        }
    ),
    "router": frozenset(),
    "planner": frozenset(),
    "analyst": frozenset(),
    "verifier": frozenset(),
}


class ToolRunner:
    """Executes registered read-only tools under per-role and per-run guardrails."""

    def __init__(
        self,
        tools: RepoTools,
        settings: Settings | None = None,
        *,
        tracer: RunTracer | None = None,
        start_time_s: float | None = None,
    ) -> None:
        self.tools = tools
        self.settings = settings or tools.settings
        self.specs: dict[str, ToolSpec] = tools.specs()
        self.counter = TokenCounter(self.settings.tiktoken_encoding)
        self.tracer = tracer
        self.start_time_s = start_time_s if start_time_s is not None else time.monotonic()
        self.call_count = 0
        self._call_history: dict[str, int] = {}

    def _check_run_limits(self, role: str, tool_name: str, args_key: str) -> str | None:
        allowed = ROLE_TOOL_ALLOWLIST.get(role, frozenset())
        if tool_name not in allowed:
            return f"blocked: role '{role}' is not allowed to call tool '{tool_name}'"
        if tool_name not in self.specs:
            return f"unknown tool: '{tool_name}'"
        if self.call_count >= self.settings.max_tool_calls:
            return f"limit reached: max_tool_calls ({self.settings.max_tool_calls}) exceeded"
        elapsed = time.monotonic() - self.start_time_s
        if elapsed > self.settings.max_run_seconds:
            return f"limit reached: max_run_seconds ({self.settings.max_run_seconds}s) exceeded"
        seen = self._call_history.get(args_key, 0)
        if seen >= self.settings.max_repeated_tool_calls:
            return f"loop detected: identical call to '{tool_name}' repeated"
        return None

    def run(self, role: str, tool_name: str, raw_args: dict[str, Any]) -> ToolResult:
        """Validate, execute, and cap output for one tool call; never raises stack traces."""
        canonical_args = json.dumps({"tool": tool_name, "args": raw_args}, sort_keys=True)
        limit_err = self._check_run_limits(role, tool_name, canonical_args)
        if limit_err is not None:
            return self._record_span(
                tool_name, raw_args, ToolResult(ok=False, tool=tool_name, error=limit_err)
            )

        spec = self.specs[tool_name]
        if not spec.is_read_only or spec.requires_approval:
            err = f"blocked: tool '{tool_name}' requires write approval"
            return self._record_span(
                tool_name, raw_args, ToolResult(ok=False, tool=tool_name, error=err)
            )

        try:
            validated_args = spec.input_model.model_validate(raw_args)
        except ValidationError as exc:
            err = f"invalid arguments for '{tool_name}': {exc.errors()[0].get('msg', exc)}"
            return self._record_span(
                tool_name, raw_args, ToolResult(ok=False, tool=tool_name, error=err)
            )

        self.call_count += 1
        self._call_history[canonical_args] = self._call_history.get(canonical_args, 0) + 1

        try:
            raw_out = spec.handler(validated_args)
            result = self._format_output(tool_name, raw_out)
        except ToolSecurityError as exc:
            result = ToolResult(ok=False, tool=tool_name, error=str(exc))
        except Exception as exc:  # noqa: BLE001
            result = ToolResult(ok=False, tool=tool_name, error=f"tool error: {exc}")

        return self._record_span(tool_name, raw_args, result)

    def _format_output(self, tool_name: str, raw_out: list[ToolSnippet] | str) -> ToolResult:
        max_lines = self.settings.tool_max_lines
        max_tokens = self.settings.tool_max_tokens

        if isinstance(raw_out, str):
            safe_str = redact_sensitive_text(raw_out)
            trimmed, truncated = truncate_text_by_lines(
                safe_str, self.counter, max_lines, max_tokens
            )
            return ToolResult(
                ok=True,
                tool=tool_name,
                text=trimmed,
                truncated=truncated,
                token_count=self.counter.count(trimmed),
            )

        capped_items: list[ToolSnippet] = []
        used_tokens = 0
        any_truncated = False

        for snippet in raw_out:
            safe_content = redact_sensitive_text(snippet.content)
            rem_tokens = max(60, max_tokens - used_tokens)
            if used_tokens >= max_tokens:
                any_truncated = True
                break

            trimmed_content, was_trimmed = truncate_text_by_lines(
                safe_content, self.counter, max_lines, rem_tokens
            )
            if not trimmed_content and safe_content:
                any_truncated = True
                break

            # Adjust reported end_line when trailing lines were truncated at line boundary
            kept_lines = len(trimmed_content.splitlines())
            adj_end = (
                snippet.start_line + kept_lines - 1
                if was_trimmed and kept_lines > 0
                else snippet.end_line
            )
            note = snippet.note
            if was_trimmed:
                any_truncated = True
                suffix = "truncated at line boundary"
                note = f"{note}; {suffix}" if note else suffix

            tok = self.counter.count(trimmed_content)
            used_tokens += tok
            capped_items.append(
                snippet.model_copy(
                    update={"content": trimmed_content, "end_line": adj_end, "note": note}
                )
            )

        return ToolResult(
            ok=True,
            tool=tool_name,
            items=capped_items,
            truncated=any_truncated,
            token_count=used_tokens,
        )

    def _record_span(
        self, tool_name: str, raw_args: dict[str, Any], result: ToolResult
    ) -> ToolResult:
        if self.tracer is None:
            return result
        with self.tracer.span(
            f"tool:{tool_name}",
            "tool_call",
            tool=tool_name,
            args=raw_args,
            ok=result.ok,
            item_count=len(result.items),
            token_count=result.token_count,
            truncated=result.truncated,
            error=result.error or "",
        ):
            pass
        return result
