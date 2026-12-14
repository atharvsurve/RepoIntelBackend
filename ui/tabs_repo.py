"""Repository management, visual architecture browser, and search/context UI tabs."""

from __future__ import annotations

import streamlit as st

from ui.client import ApiClientError, RepoIntelApiClient
from ui.visuals import (
    badge_html,
    build_dependency_dot,
    build_symbol_relations_dot,
    parse_repo_map_ranks,
    status_tone,
)


def render_repositories_tab(client: RepoIntelApiClient) -> str | None:
    """Render repo ingestion, visual language stats, and lifecycle actions."""
    with st.expander("Add Repository (Git URL or ZIP)", expanded=False):
        col_git, col_zip = st.columns(2)
        with col_git, st.form("git_repo_form"):
            st.markdown("**By HTTPS Git URL**")
            git_url = st.text_input("Git URL", placeholder="https://github.com/org/repo.git")
            git_ref = st.text_input("Branch / Ref (optional)")
            git_token = st.text_input("Private Token (optional)", type="password")
            git_name = st.text_input("Display Name (optional)")
            if st.form_submit_button("Clone & Index", use_container_width=True):
                try:
                    res = client.create_repo_git(
                        url=git_url,
                        ref=git_ref or None,
                        token=git_token or None,
                        name=git_name or None,
                    )
                    st.success(f"Queued `{res['id']}` (job `{res.get('job_id')}`)")
                    st.session_state["active_repo_id"] = res["id"]
                except ApiClientError as exc:
                    st.error(str(exc))

        with col_zip, st.form("zip_repo_form"):
            st.markdown("**By ZIP Upload**")
            up_file = st.file_uploader("Choose a .zip archive", type=["zip"])
            up_name = st.text_input("Repository Name (optional)")
            if st.form_submit_button("Upload & Index", use_container_width=True):
                if up_file is None:
                    st.warning("Please select a ZIP file first.")
                else:
                    try:
                        res = client.upload_repo_zip(
                            filename=up_file.name,
                            content=up_file.getvalue(),
                            name=up_name or None,
                        )
                        st.success(f"Uploaded `{res['id']}` (job `{res.get('job_id')}`)")
                        st.session_state["active_repo_id"] = res["id"]
                    except ApiClientError as exc:
                        st.error(str(exc))

    c1, c2 = st.columns([4, 1])
    c1.subheader("Workspace Repositories")
    if c2.button("Refresh", use_container_width=True):
        st.rerun()

    try:
        repos = client.list_repos(limit=50).get("items", [])
    except ApiClientError as exc:
        st.error(str(exc))
        return None

    if not repos:
        st.info("No repositories yet. Open 'Add Repository' above to upload a ZIP or clone a repo.")
        return None

    labels = {f"{r['name']} ({r['id']}) — [{r['status']}]": r["id"] for r in repos}
    active_id = st.session_state.get("active_repo_id")
    default_idx = next((i for i, rid in enumerate(labels.values()) if rid == active_id), 0)

    chosen_label = st.selectbox("Active Repository", list(labels.keys()), index=default_idx)
    repo_id = labels[chosen_label]
    st.session_state["active_repo_id"] = repo_id
    selected = next(r for r in repos if r["id"] == repo_id)

    st.markdown(
        f"{badge_html(selected['status'].upper(), status_tone(selected['status']))}"
        f"{badge_html(selected['source_type'], 'neutral')}"
        f" <code>{selected['id']}</code>",
        unsafe_allow_html=True,
    )

    stats = selected.get("stats") or {}
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Files", stats.get("files", 0))
    m2.metric("Symbols", stats.get("symbols", 0))
    m3.metric("Chunks", stats.get("chunks", 0))
    m4.metric("Skipped Secrets", stats.get("skipped_sensitive", 0))
    m5.metric("Languages", len(stats.get("languages") or {}))

    langs = stats.get("languages") or {}
    if langs:
        st.markdown("**Language Distribution**")
        st.bar_chart(langs, horizontal=True, height=180)

    if selected.get("error_message"):
        st.error(f"Last error: {selected['error_message']}")

    a1, a2, a3 = st.columns(3)
    if a1.button("Incremental Reindex", use_container_width=True):
        try:
            job = client.reindex_repo(repo_id, full=False)
            st.info(f"Reindex job queued: `{job['id']}`")
        except ApiClientError as exc:
            st.error(str(exc))
    if a2.button("Full Reindex", use_container_width=True):
        try:
            job = client.reindex_repo(repo_id, full=True)
            st.info(f"Full reindex job queued: `{job['id']}`")
        except ApiClientError as exc:
            st.error(str(exc))
    if a3.button("Delete Repository", type="secondary", use_container_width=True):
        try:
            job = client.delete_repo(repo_id)
            st.warning(f"Delete job queued: `{job['id']}`")
        except ApiClientError as exc:
            st.error(str(exc))

    return repo_id


def render_browse_tab(client: RepoIntelApiClient, repo_id: str | None) -> None:
    """Render visual dependency graph, symbol ego-graph, repo map, and file viewer."""
    if not repo_id:
        st.info("Select a ready repository in the Repositories tab first.")
        return

    sub_graph, sub_syms, sub_map, sub_files = st.tabs(
        ["Dependency Graph", "Symbol Relations Diagram", "Repo Map & Centrality", "Files & Code"]
    )

    with sub_graph:
        st.caption(
            "Colors: Indigo = Class/Interface, Cyan = Method/Function, "
            "Green = Test, Slate = File."
        )
        c1, c2, c3 = st.columns(3)
        f_prefix = c1.text_input("File Prefix Filter", value="src/")
        rel_type = c2.selectbox(
            "Relationship Type (optional)",
            ["", "calls", "imports", "inherits", "implements", "tests", "contains"],
        )
        g_limit = int(c3.number_input("Node Limit", min_value=1, max_value=200, value=40))
        if st.button("Render Dependency Graph", type="primary"):
            try:
                g = client.get_graph(
                    repo_id,
                    file_prefix=f_prefix or None,
                    relationship_type=rel_type or None,
                    limit=g_limit,
                )
                nodes, edges = g.get("nodes", []), g.get("edges", [])
                m1, m2 = st.columns(2)
                m1.metric("Nodes", len(nodes))
                m2.metric("Edges", len(edges))
                if nodes or edges:
                    st.graphviz_chart(build_dependency_dot(nodes, edges), use_container_width=True)
                else:
                    st.info("No graph nodes matched that filter.")
                with st.expander("Raw Nodes & Edges Table"):
                    st.dataframe(nodes, use_container_width=True)
                    st.dataframe(edges, use_container_width=True)
            except ApiClientError as exc:
                st.error(str(exc))

    with sub_syms:
        q = st.text_input("Filter symbols (name/path)", placeholder="e.g. register or Controller")
        try:
            syms = client.list_symbols(repo_id, q=q or None, limit=50).get("items", [])
            if syms:
                sym_map = {
                    f"{s['qualified_name']} [{s['symbol_type']}] ({s['file_path']})": s["id"]
                    for s in syms
                }
                c1, c2 = st.columns([3, 1])
                chosen_sym = c1.selectbox("Select Symbol", list(sym_map.keys()))
                hops = c2.radio("Hops", [1, 2], horizontal=True)
                if st.button("Visualize Symbol Neighborhood", type="primary"):
                    rel = client.get_symbol_relations(
                        repo_id, sym_map[chosen_sym], hops=int(hops)
                    )
                    st.graphviz_chart(
                        build_symbol_relations_dot(
                            rel.get("qualified_name", chosen_sym), rel.get("relations")
                        ),
                        use_container_width=True,
                    )
                    with st.expander("Raw Relations JSON"):
                        st.json(rel)
            with st.expander(f"Symbol Directory ({len(syms)} shown)"):
                st.dataframe(syms, use_container_width=True)
        except ApiClientError as exc:
            st.error(str(exc))

    with sub_map:
        budget = st.slider("Map Token Budget", 200, 4000, 1200, step=200)
        if st.button("Load Repo Map & Centrality", type="primary"):
            try:
                res = client.get_repo_map(repo_id, token_budget=budget)
                ranks = parse_repo_map_ranks(res["repo_map"])
                if ranks:
                    st.markdown("**Top Files by PageRank Centrality**")
                    st.bar_chart(dict(list(ranks.items())[:15]), horizontal=True, height=260)
                st.markdown("**Architecture Map**")
                st.code(res["repo_map"], language="text")
            except ApiClientError as exc:
                st.error(str(exc))

    with sub_files:
        try:
            files = client.list_files(repo_id, limit=200).get("items", [])
            cat_counts: dict[str, int] = {}
            for f in files:
                cat = str(f.get("category", "other"))
                cat_counts[cat] = cat_counts.get(cat, 0) + 1
            if cat_counts:
                st.bar_chart(cat_counts, horizontal=True, height=160)
            file_paths = [f["relative_path"] for f in files]
            path_input = st.selectbox("Select file", file_paths) if file_paths else ""
            custom_path = st.text_input("Or enter path (sandboxed)", value=path_input)
            c1, c2 = st.columns(2)
            start_ln = int(c1.number_input("Start line", min_value=1, value=1))
            end_ln = int(c2.number_input("End line", min_value=1, value=120))
            if st.button("Read File") and custom_path:
                res = client.get_file_content(
                    repo_id, path=custom_path, start_line=start_ln, end_line=end_ln
                )
                st.code(res["content"], line_numbers=True)
            with st.expander(f"File Inventory ({len(files)} files)"):
                st.dataframe(files, use_container_width=True)
        except ApiClientError as exc:
            st.error(str(exc))


def render_search_tab(client: RepoIntelApiClient, repo_id: str | None) -> None:
    """Render hybrid search with score chart and ContextPackage budget breakdown."""
    if not repo_id:
        st.info("Select a ready repository in the Repositories tab first.")
        return

    col_s, col_c = st.columns(2)
    with col_s:
        st.subheader("Hybrid Search")
        s_query = st.text_input("Search Query", value="create")
        c1, c2 = st.columns(2)
        s_mode = c1.selectbox("Mode", ["rrf", "keyword", "semantic", "structural"])
        s_k = int(c2.number_input("Top K", min_value=1, max_value=50, value=10))
        if st.button("Run Search", type="primary") and s_query:
            try:
                res = client.search(repo_id, query=s_query, k=s_k, mode=s_mode)
                hits = res.get("hits", [])
                st.caption(f"Found {len(hits)} hit(s) (`mode={res.get('mode', s_mode)}`)")
                if not hits:
                    st.info("No matching symbols or chunks found for that query.")
                else:
                    scores = {
                        (h.get("qualified_name") or h["file_path"]).split(".")[-1]: h["score"]
                        for h in hits[:10]
                    }
                    st.bar_chart(scores, horizontal=True, height=200)
                for i, h in enumerate(hits, start=1):
                    name_or_path = h.get("qualified_name") or h["file_path"]
                    title = f"{i}. {name_or_path} — score {h['score']:.4f}"
                    with st.expander(title, expanded=(i == 1)):
                        loc = f"{h['file_path']}:{h['start_line']}-{h['end_line']}"
                        st.markdown(
                            f"{badge_html(h.get('source', s_mode), 'info')} "
                            f"`{loc}` | Reasons: {', '.join(h.get('reasons') or [])}",
                            unsafe_allow_html=True,
                        )
                        st.code(h.get("snippet") or h.get("signature") or "")
            except ApiClientError as exc:
                st.error(str(exc))

    with col_c:
        st.subheader("Context Package Builder")
        c_query = st.text_input("Context Query", value="How does this service work?")
        c_budget = st.slider("Context Token Budget", 200, 12000, 3000, step=200)
        if st.button("Build Context", type="primary") and c_query:
            try:
                pkg = client.build_context(repo_id, query=c_query, token_budget=c_budget)
                used = int(pkg["total_token_count"])
                ratio = min(1.0, used / max(1, c_budget))
                st.progress(ratio, text=f"Token Budget Used: {used} / {c_budget}")
                comp = {
                    "Relevant Symbols": len(pkg.get("relevant_symbols", [])),
                    "Dependencies": len(pkg.get("dependency_information", [])),
                    "Related Tests": len(pkg.get("related_tests", [])),
                    "Excluded/Summarized": len(pkg.get("excluded_or_summarized", [])),
                }
                st.bar_chart(comp, horizontal=True, height=160)
                for item in pkg.get("relevant_symbols", []):
                    title = (
                        f"{item.get('qualified_name') or item['file_path']} "
                        f"({item['start_line']}-{item['end_line']})"
                    )
                    with st.expander(title):
                        st.code(item.get("content", ""))
                with st.expander("Excluded or Summarized"):
                    st.json(pkg.get("excluded_or_summarized", []))
            except ApiClientError as exc:
                st.error(str(exc))
