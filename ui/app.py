"""Streamlit entry point for testing all RepoIntel FastAPI endpoints interactively."""

from __future__ import annotations

import streamlit as st

from ui.client import ApiClientError, RepoIntelApiClient
from ui.tabs_repo import render_browse_tab, render_repositories_tab, render_search_tab
from ui.tabs_runs import render_ops_tab, render_runs_tab
from ui.visuals import badge_html, inject_theme, status_tone

st.set_page_config(page_title="RepoIntel — AI Code & PR Intelligence", layout="wide")
inject_theme()

st.markdown(
    """
    <div class="ri-hero">
        <h1>RepoIntel — Code &amp; PR Intelligence</h1>
        <p>Graph-grounded code search, architecture mapping, and multi-agent PR review.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.header("Connection")
    base_url = st.text_input("FastAPI Base URL", value="http://127.0.0.1:8000")
    api_key = st.text_input("Bearer API Key", type="password", placeholder="ri_...")
    st.caption(
        "Create a key via CLI:\n"
        "`.venv\\Scripts\\python.exe -m app.main api-key create "
        "--name ui --scopes read,write,admin`"
    )

client = RepoIntelApiClient(base_url=base_url, api_key=api_key)

with st.sidebar:
    st.divider()
    try:
        ready = client.health_ready()
        st.markdown(
            badge_html(f"API: {ready['status']}", status_tone(ready["status"])),
            unsafe_allow_html=True,
        )
        with st.expander("Readiness Checks"):
            for k, v in ready["checks"].items():
                st.markdown(
                    f"{badge_html('OK' if v else 'DOWN', 'success' if v else 'danger')} `{k}`",
                    unsafe_allow_html=True,
                )
    except Exception as exc:  # noqa: BLE001
        st.error(f"API unreachable: {exc}")

    if api_key:
        try:
            meta = client.meta_providers()
            cloud_badge = badge_html(
                "Cloud: ON" if meta["server_allow_cloud"] else "Local Only",
                "warning" if meta["server_allow_cloud"] else "info",
            )
            eng_badge = badge_html(f"Engine: {meta['default_engine']}", "neutral")
            st.markdown(f"{eng_badge} {cloud_badge}", unsafe_allow_html=True)
        except ApiClientError as exc:
            st.warning(str(exc))

t_repos, t_browse, t_search, t_runs, t_ops = st.tabs(
    [
        "Repositories",
        "Architecture & Graph",
        "Search & Context",
        "Ask / PR Review (Live)",
        "Jobs, Usage & Evals",
    ]
)

with t_repos:
    active_repo_id = render_repositories_tab(client)

with t_browse:
    render_browse_tab(client, active_repo_id)

with t_search:
    render_search_tab(client, active_repo_id)

with t_runs:
    render_runs_tab(client, active_repo_id)

with t_ops:
    render_ops_tab(client)
