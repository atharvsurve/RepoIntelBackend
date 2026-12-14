"""Run execution (live SSE pipeline), PR-review findings, trace charts, and ops UI tabs."""

from __future__ import annotations

from typing import Any

import streamlit as st

from ui.client import ApiClientError, RepoIntelApiClient
from ui.visuals import badge_html, build_pipeline_dot, status_tone


def _render_findings(findings: list[dict[str, Any]]) -> None:
    if not findings:
        return
    st.markdown("#### Review Findings")
    for f in findings:
        sev = str(f.get("severity", "info"))
        cat = str(f.get("category", "review"))
        title = str(f.get("title", "Finding"))
        st.markdown(
            f'<div class="ri-card">'
            f"{badge_html(sev.upper(), status_tone(sev))} "
            f"{badge_html(cat, 'info')} <strong>{title}</strong><br>"
            f"<small><code>{f.get('file_path', '')}:{f.get('line_range', '')}</code>"
            f" — <code>{f.get('affected_method', '')}</code></small>"
            f"</div>",
            unsafe_allow_html=True,
        )
        with st.expander("Details & Suggested Fix"):
            if f.get("explanation"):
                st.markdown(f"**Explanation:** {f['explanation']}")
            if f.get("impact"):
                st.markdown(f"**Impact:** {f['impact']}")
            if f.get("suggested_fix"):
                st.markdown(f"**Suggested Fix:** {f['suggested_fix']}")
            if f.get("evidence_ids"):
                st.caption(f"Evidence: {', '.join(f['evidence_ids'])}")


def _render_run_detail(client: RepoIntelApiClient, run_id: str) -> None:
    try:
        detail = client.get_run(run_id)
    except ApiClientError as exc:
        st.error(str(exc))
        return

    fallback_ver = "VERIFIED" if detail["verified"] else "UNVERIFIED"
    ver_label = str(detail.get("verification_status") or fallback_ver)
    badges = (
        f"{badge_html(detail['status'].upper(), status_tone(detail['status']))}"
        f"{badge_html(ver_label, status_tone(ver_label))}"
        f"{badge_html(detail.get('stop_reason') or 'running', 'neutral')}"
        f"{badge_html(detail.get('engine', ''), 'info')}"
    )
    st.markdown(badges, unsafe_allow_html=True)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Tokens", detail.get("tokens_total", 0))
    c2.metric("Cost (USD)", f"${detail.get('cost_usd', 0.0):.5f}")
    c3.metric("Latency (ms)", f"{detail.get('latency_ms', 0.0):.1f}")
    c4.metric("Cloud Used", "Yes" if detail.get("cloud_used") else "No")

    by_agent = detail.get("tokens_by_agent") or {}
    if by_agent:
        st.caption("Tokens by Agent")
        st.bar_chart(by_agent, horizontal=True, height=160)

    b1, b2 = st.columns(2)
    if b1.button("Cancel Run", key=f"cancel_{run_id}"):
        try:
            st.json(client.cancel_run(run_id))
        except ApiClientError as exc:
            st.error(str(exc))
    if b2.button("Resume Run", key=f"resume_{run_id}"):
        try:
            st.json(client.resume_run(run_id))
        except ApiClientError as exc:
            st.error(str(exc))

    if detail.get("error_detail"):
        st.warning(f"Detail: {detail['error_detail']}")

    t_ans, t_ev, t_tr = st.tabs(["Answer & Review Findings", "Evidence Pack", "Trace & Latency"])
    with t_ans:
        st.markdown(detail.get("answer") or "_No answer generated yet._")
        _render_findings(detail.get("findings") or [])
        claims = detail.get("claims") or []
        if claims:
            with st.expander(f"Grounded Claims ({len(claims)})"):
                for cl in claims:
                    eids = ", ".join(cl.get("evidence_ids") or [])
                    st.markdown(f"- {cl.get('statement', '')} `{eids}`")
        excluded = detail.get("excluded_or_summarized") or []
        if excluded:
            with st.expander(f"Excluded or Summarized ({len(excluded)})"):
                st.json(excluded)

    with t_ev:
        try:
            ev = client.get_run_evidence(run_id)
            if not ev:
                st.info("No evidence items recorded for this run.")
            for item in ev:
                hdr = (
                    f"[{item['evidence_id']}] {item['file_path']}:"
                    f"{item['start_line']}-{item['end_line']} "
                    f"({item.get('qualified_name') or 'snippet'})"
                )
                with st.expander(hdr):
                    src_tool = item.get("source_tool", "")
                    st.caption(f"Source: `{src_tool}` | Score: {item.get('score', 0):.3f}")
                    st.code(item["content"])
        except ApiClientError as exc:
            st.error(str(exc))

    with t_tr:
        try:
            tr = client.get_run_trace(run_id)
            spans = tr.get("spans", [])
            latencies: dict[str, float] = {}
            for sp in spans:
                name = str(sp.get("name", sp.get("kind", "span")))
                dur = sp.get("duration_ms")
                if isinstance(dur, (int, float)):
                    latencies[name] = latencies.get(name, 0.0) + float(dur)
            if latencies:
                st.markdown("**Span Latency Breakdown (ms)**")
                st.bar_chart(latencies, horizontal=True, height=220)
            with st.expander(f"Raw Span Trace ({len(spans)} spans)"):
                st.json(spans)
        except ApiClientError as exc:
            st.error(str(exc))


def render_runs_tab(client: RepoIntelApiClient, repo_id: str | None) -> None:
    """Render run creation form, live SSE pipeline diagram, and run inspection."""
    if not repo_id:
        st.info("Select a ready repository in the Repositories tab first.")
        return

    with st.form("create_run_form"):
        st.subheader("Start Ask / PR Review Run")
        query = st.text_area(
            "Question or Review Prompt",
            height=90,
            placeholder="e.g. Review customer registration validation and error handling",
        )
        c1, c2, c3, c4 = st.columns(4)
        task_type = c1.selectbox("Task Type", ["review", "ask"])
        mode = c2.selectbox("Mode", ["multiagent", "baseline"])
        engine = c3.selectbox("Engine", ["langgraph"])
        provider = c4.selectbox("Provider", ["openrouter", "ollama", "gemini"])
        c5, c6 = st.columns(2)
        allow_cloud = c5.checkbox(
            "Allow Cloud (requires server REPOINTEL_ALLOW_CLOUD=true)", value=True
        )
        budget = int(c6.number_input("Token Budget", min_value=500, max_value=100000, value=24000))
        submitted = st.form_submit_button("Start & Stream Run", type="primary")

    if submitted and query.strip():
        try:
            run = client.create_run(
                repo_id,
                task_type=task_type,
                query=query.strip(),
                mode=mode,
                engine=engine,
                provider=provider,
                budget_tokens=budget,
                allow_cloud=allow_cloud,
            )
            run_id = run["id"]
            st.session_state["active_run_id"] = run_id
            completed: set[str] = set()
            failed_stage: str | None = None
            diagram_slot = st.empty()
            diagram_slot.graphviz_chart(build_pipeline_dot(completed), use_container_width=True)

            with st.status(f"Streaming events for `{run_id}`...", expanded=True) as status_box:
                for ev in client.stream_run_events(run_id):
                    payload = ev.data.get("payload", {})
                    node = str(payload.get("node") or payload.get("agent") or "")
                    if ev.event == "agent.completed" and node:
                        completed.add(node)
                    elif ev.event == "run.failed":
                        failed_stage = node or "analyst"
                    diagram_slot.graphviz_chart(
                        build_pipeline_dot(completed, active=node or None, failed=failed_stage),
                        use_container_width=True,
                    )
                    st.write(f"`seq={ev.id}` **{ev.event}** — `{payload}`")
                status_box.update(label=f"Run `{run_id}` stream finished", state="complete")
        except ApiClientError as exc:
            st.error(str(exc))

    st.divider()
    st.subheader("Run History & Inspector")
    try:
        runs = client.list_runs(repository_id=repo_id, limit=25).get("items", [])
    except ApiClientError as exc:
        st.error(str(exc))
        return

    if not runs:
        st.info("No runs for this repository yet.")
        return

    labels = {
        f"{r['id']} | {r['task_type']}/{r['mode']}/{r['engine']} | {r['status']}": r["id"]
        for r in runs
    }
    active_run = st.session_state.get("active_run_id")
    idx = next((i for i, rid in enumerate(labels.values()) if rid == active_run), 0)
    chosen = st.selectbox("Select Run to Inspect", list(labels.keys()), index=idx)
    chosen_id = labels[chosen]
    st.session_state["active_run_id"] = chosen_id
    _render_run_detail(client, chosen_id)


def render_ops_tab(client: RepoIntelApiClient) -> None:
    """Render Jobs, Usage charts, Admin Evals comparison, and Prometheus /metrics."""
    t_jobs, t_usage, t_evals, t_metrics = st.tabs(
        ["Jobs", "Usage & Cost", "Evals (Admin)", "Metrics (Admin)"]
    )

    with t_jobs:
        if st.button("Refresh Jobs"):
            st.rerun()
        try:
            jobs = client.list_jobs(limit=50).get("items", [])
            for j in jobs[:10]:
                st.markdown(
                    f"{badge_html(j['status'].upper(), status_tone(j['status']))} "
                    f"`{j['id']}` — **{j['type']}** ({j.get('stage', '')})",
                    unsafe_allow_html=True,
                )
                st.progress(min(100, max(0, int(j.get("progress", 0)))) / 100.0)
            with st.expander(f"All Jobs Table ({len(jobs)})"):
                st.dataframe(jobs, use_container_width=True)
            if jobs:
                jid = st.selectbox("Cancel Job", [j["id"] for j in jobs])
                if st.button("Cancel Selected Job"):
                    st.json(client.cancel_job(jid))
        except ApiClientError as exc:
            st.error(str(exc))

    with t_usage:
        try:
            u = client.usage()
            c1, c2, c3 = st.columns(3)
            c1.metric("Total Runs", u["total_runs"])
            c2.metric("Total Tokens", u["total_tokens"])
            c3.metric("Total Cost (USD)", f"${u['total_cost_usd']:.5f}")
            by_day = u.get("by_day") or []
            if by_day:
                st.markdown("**Daily Token Usage**")
                day_chart = {str(d.get("day", i)): d.get("tokens", 0) for i, d in enumerate(by_day)}
                st.bar_chart(day_chart, height=200)
            by_repo = u.get("by_repository") or []
            if by_repo:
                st.markdown("**Tokens by Repository**")
                repo_chart = {
                    str(r.get("repository_id", i)): r.get("tokens", 0)
                    for i, r in enumerate(by_repo)
                }
                st.bar_chart(repo_chart, horizontal=True, height=200)
        except ApiClientError as exc:
            st.error(str(exc))

    with t_evals:
        try:
            datasets = client.list_eval_datasets()
            ds_paths = [d["path"] for d in datasets] or ["evals/core.yaml"]
            ds = st.selectbox("Dataset", ds_paths)
            emode = st.selectbox(
                "Eval Mode", ["all", "langgraph", "multiagent", "baseline", "both"]
            )
            if st.button("Start Eval Run", type="primary"):
                res = client.start_eval_run(dataset=ds, mode=emode)
                st.session_state["last_eval_id"] = res["id"]
                st.success(f"Eval job queued: `{res['id']}`")
            eval_id = st.text_input(
                "Eval Job ID", value=st.session_state.get("last_eval_id", "")
            )
            if eval_id and st.button("Load Eval Report"):
                er = client.get_eval_run(eval_id)
                report = er.get("report") or {}
                summaries = report.get("summaries") or []
                if summaries:
                    pass_chart = {s["mode"]: round(s["pass_rate"] * 100, 1) for s in summaries}
                    st.markdown("**Pass Rate by Mode (%)**")
                    st.bar_chart(pass_chart, height=200)
                with st.expander("Full Eval Report JSON"):
                    st.json(er)
        except ApiClientError as exc:
            st.error(str(exc))

    with t_metrics:
        if st.button("Fetch /metrics"):
            try:
                st.code(client.metrics(), language="text")
            except ApiClientError as exc:
                st.error(str(exc))
