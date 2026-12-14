"""Shared styling, status badges, and Graphviz DOT diagram builders for the Streamlit UI."""

from __future__ import annotations

import html
import re
from typing import Any

import streamlit as st

_TONE_COLORS: dict[str, tuple[str, str]] = {
    "success": ("#10b981", "#064e3b"),
    "info": ("#6366f1", "#1e1b4b"),
    "warning": ("#f59e0b", "#451a03"),
    "danger": ("#ef4444", "#450a0a"),
    "neutral": ("#94a3b8", "#1e293b"),
}

_NODE_COLORS: dict[str, str] = {
    "class": "#6366f1",
    "interface": "#8b5cf6",
    "method": "#0ea5e9",
    "function": "#06b6d4",
    "test": "#10b981",
    "file": "#64748b",
}

_EDGE_STYLES: dict[str, tuple[str, str]] = {
    "calls": ("#38bdf8", "solid"),
    "implements": ("#a78bfa", "dashed"),
    "inherits": ("#c084fc", "dashed"),
    "tests": ("#34d399", "dotted"),
    "imports": ("#94a3b8", "solid"),
    "contains": ("#475569", "dotted"),
}

_PIPELINE_STAGES: list[tuple[str, str]] = [
    ("input_guard", "Input Guard"),
    ("router", "Router"),
    ("base_context", "Base Context"),
    ("planner", "Planner"),
    ("retriever", "Retriever"),
    ("analyst", "Analyst"),
    ("verifier", "Verifier"),
    ("output_guard", "Output Guard"),
]


def inject_theme() -> None:
    """Inject modern card, pill, and hero styling into the Streamlit page."""
    st.markdown(
        """
        <style>
        .ri-hero {
            background: linear-gradient(135deg, #0f172a 0%, #1e1b4b 55%, #312e81 100%);
            border: 1px solid rgba(129, 140, 248, 0.28);
            border-radius: 16px;
            padding: 1.25rem 1.5rem;
            margin-bottom: 1rem;
            color: #f8fafc;
        }
        .ri-hero h1 {
            margin: 0;
            font-size: 1.75rem;
            font-weight: 700;
            letter-spacing: -0.02em;
        }
        .ri-hero p {
            margin: 0.35rem 0 0 0;
            color: #cbd5e1;
            font-size: 0.95rem;
        }
        .ri-pill {
            display: inline-block;
            padding: 0.2rem 0.65rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            letter-spacing: 0.02em;
            margin-right: 0.35rem;
        }
        .ri-card {
            border: 1px solid rgba(148, 163, 184, 0.22);
            border-radius: 12px;
            padding: 0.9rem 1.1rem;
            margin-bottom: 0.75rem;
            background: rgba(15, 23, 42, 0.35);
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def badge_html(label: str, tone: str = "neutral") -> str:
    """Return an escaped HTML pill badge."""
    fg, bg = _TONE_COLORS.get(tone, _TONE_COLORS["neutral"])
    safe = html.escape(label)
    return (
        f'<span class="ri-pill" style="color:{fg};background:{bg};'
        f'border:1px solid {fg}44;">{safe}</span>'
    )


def status_tone(status: str) -> str:
    """Map repository, run, or verification status strings to UI badge tones."""
    low = status.lower()
    if low in {"ready", "completed", "succeeded", "verified", "ok", "true", "pass"}:
        return "success"
    if low in {"running", "indexing", "cloning", "queued", "partially_verified"}:
        return "info"
    if low in {"cancelled", "warning", "medium", "potential_risk"}:
        return "warning"
    if low in {"failed", "unverified", "high", "critical", "confirmed_defect", "error"}:
        return "danger"
    return "neutral"


def _dot_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def build_dependency_dot(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> str:
    """Build a Graphviz DOT string for the repository dependency graph."""
    lines = [
        "digraph RepoGraph {",
        '  graph [rankdir=LR, bgcolor="transparent", splines=true, overlap=false];',
        '  node [shape=box, style="rounded,filled", fontname="Inter,Arial", '
        'fontsize=10, fontcolor="#f8fafc", penwidth=1.2];',
        '  edge [fontname="Inter,Arial", fontsize=9, fontcolor="#cbd5e1"];',
    ]
    node_ids: set[str] = set()
    for n in nodes:
        nid = str(n.get("id", ""))
        if not nid:
            continue
        node_ids.add(nid)
        qname = str(n.get("qualified_name") or nid)
        short = qname.split(".")[-1] if "." in qname else qname
        ntype = str(n.get("node_type", "symbol")).lower()
        color = _NODE_COLORS.get(ntype, "#475569")
        fpath = str(n.get("file_path", ""))
        label = f"{short}\\n[{ntype}]" if not fpath else f"{short}\\n{fpath.split('/')[-1]}"
        lines.append(
            f'  "{_dot_escape(nid)}" [label="{_dot_escape(label)}", '
            f'fillcolor="{color}cc", color="{color}"];'
        )

    for e in edges:
        src = str(e.get("source", ""))
        tgt = str(e.get("target", ""))
        if not src or not tgt:
            continue
        if src not in node_ids:
            lines.append(f'  "{_dot_escape(src)}" [fillcolor="#475569cc", color="#64748b"];')
            node_ids.add(src)
        if tgt not in node_ids:
            lines.append(f'  "{_dot_escape(tgt)}" [fillcolor="#475569cc", color="#64748b"];')
            node_ids.add(tgt)
        rel = str(e.get("relationship_type", "rel")).lower()
        ecolor, estyle = _EDGE_STYLES.get(rel, ("#94a3b8", "solid"))
        conf = e.get("confidence")
        lbl = f"{rel} ({conf:.2f})" if isinstance(conf, (int, float)) else rel
        lines.append(
            f'  "{_dot_escape(src)}" -> "{_dot_escape(tgt)}" '
            f'[label="{_dot_escape(lbl)}", color="{ecolor}", style="{estyle}"];'
        )

    lines.append("}")
    return "\n".join(lines)


def build_symbol_relations_dot(center_name: str, relations: Any) -> str:
    """Build an ego-graph DOT diagram around a selected symbol."""
    lines = [
        "digraph SymbolEgo {",
        '  graph [rankdir=LR, bgcolor="transparent", splines=true];',
        '  node [shape=box, style="rounded,filled", fontname="Inter,Arial", '
        'fontsize=10, fontcolor="#f8fafc"];',
        '  edge [fontname="Inter,Arial", fontsize=9, fontcolor="#cbd5e1"];',
        f'  "__center__" [label="{_dot_escape(center_name)}", '
        'fillcolor="#6366f1", color="#a5b4fc", penwidth=2.0];',
    ]

    def _add_neighbors(items: list[Any], rel_name: str, incoming: bool) -> None:
        ecolor, estyle = _EDGE_STYLES.get(rel_name.rstrip("s"), ("#38bdf8", "solid"))
        for idx, item in enumerate(items[:15]):
            if isinstance(item, dict):
                label = str(
                    item.get("qualified_name")
                    or item.get("name")
                    or item.get("target")
                    or item.get("source")
                    or item
                )
            else:
                label = str(item)
            nid = f"{rel_name}_{idx}"
            lines.append(
                f'  "{_dot_escape(nid)}" [label="{_dot_escape(label)}", '
                'fillcolor="#1e293b", color="#475569"];'
            )
            if incoming:
                lines.append(
                    f'  "{_dot_escape(nid)}" -> "__center__" '
                    f'[label="{_dot_escape(rel_name)}", color="{ecolor}", style="{estyle}"];'
                )
            else:
                lines.append(
                    f'  "__center__" -> "{_dot_escape(nid)}" '
                    f'[label="{_dot_escape(rel_name)}", color="{ecolor}", style="{estyle}"];'
                )

    if isinstance(relations, dict):
        for bucket, val in relations.items():
            if isinstance(val, list):
                incoming = bucket in {"callers", "tests", "incoming", "implementations"}
                _add_neighbors(val, str(bucket), incoming)
    elif isinstance(relations, list):
        _add_neighbors(relations, "related", False)

    lines.append("}")
    return "\n".join(lines)


def build_pipeline_dot(
    completed: set[str], active: str | None = None, failed: str | None = None
) -> str:
    """Build a left-to-right Graphviz diagram of the multi-agent pipeline."""
    lines = [
        "digraph Pipeline {",
        '  graph [rankdir=LR, bgcolor="transparent"];',
        '  node [shape=box, style="rounded,filled", fontname="Inter,Arial", '
        'fontsize=10, fontcolor="#f8fafc"];',
        '  edge [color="#64748b"];',
    ]
    for idx, (key, title) in enumerate(_PIPELINE_STAGES):
        if key == failed:
            fill, border = "#ef4444cc", "#fca5a5"
        elif key == active:
            fill, border = "#6366f1", "#c7d2fe"
        elif key in completed:
            fill, border = "#10b981cc", "#6ee7b7"
        else:
            fill, border = "#1e293b", "#475569"
        lines.append(
            f'  "{key}" [label="{title}", fillcolor="{fill}", color="{border}"];'
        )
        if idx > 0:
            prev_key = _PIPELINE_STAGES[idx - 1][0]
            lines.append(f'  "{prev_key}" -> "{key}";')
    lines.append("}")
    return "\n".join(lines)


_RANK_LINE_RE = re.compile(r"^\s*([^\s(]+)\s*\((?:rank|score)=([0-9.]+)\)")


def parse_repo_map_ranks(repo_map: str) -> dict[str, float]:
    """Extract file -> PageRank score pairs from a rendered repo map for charting."""
    ranks: dict[str, float] = {}
    for line in repo_map.splitlines():
        m = _RANK_LINE_RE.match(line)
        if m:
            ranks[m.group(1)] = float(m.group(2))
    return ranks
