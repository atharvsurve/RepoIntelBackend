"""Reciprocal Rank Fusion (RRF) across independent retrieval sources."""

from __future__ import annotations

from app.models.retrieval import SearchHit


def _dedupe_key(hit: SearchHit) -> str:
    if hit.symbol_id:
        return f"sym:{hit.file_path}:{hit.symbol_id}"
    return f"span:{hit.file_path}:{hit.start_line}:{hit.end_line}"


def reciprocal_rank_fusion(
    ranked_lists: dict[str, list[SearchHit]],
    k: int = 60,
    weights: dict[str, float] | None = None,
    limit: int = 20,
) -> list[SearchHit]:
    """Fuse ranked hit lists from multiple sources via Reciprocal Rank Fusion.

    Deduplicates results sharing the same symbol (or file+line span) and preserves
    per-source ranks, per-source scores, and human-readable retrieval explanations.
    """
    source_weights = weights or {}
    fused_scores: dict[str, float] = {}
    merged: dict[str, SearchHit] = {}

    for source_name, hits in ranked_lists.items():
        w = source_weights.get(source_name, 1.0)
        for rank, hit in enumerate(hits, start=1):
            key = _dedupe_key(hit)
            contribution = w / (k + rank)
            fused_scores[key] = fused_scores.get(key, 0.0) + contribution

            if key not in merged:
                merged[key] = hit.model_copy(
                    update={
                        "source": "rrf",
                        "reasons": list(hit.reasons),
                        "per_source_ranks": {source_name: rank},
                        "per_source_scores": {source_name: hit.score},
                    }
                )
            else:
                cur = merged[key]
                # Prefer non-empty snippet, signature, and chunk-level detail if available
                best_snippet = cur.snippet if len(cur.snippet) >= len(hit.snippet) else hit.snippet
                best_sig = cur.signature or hit.signature
                best_start = min(cur.start_line, hit.start_line)
                best_end = max(cur.end_line, hit.end_line)
                combined_reasons = list(dict.fromkeys([*cur.reasons, *hit.reasons]))
                ranks = dict(cur.per_source_ranks)
                ranks[source_name] = min(ranks.get(source_name, rank), rank)
                scores = dict(cur.per_source_scores)
                scores[source_name] = max(scores.get(source_name, 0.0), hit.score)

                merged[key] = cur.model_copy(
                    update={
                        "snippet": best_snippet,
                        "signature": best_sig,
                        "start_line": best_start,
                        "end_line": best_end,
                        "reasons": combined_reasons,
                        "per_source_ranks": ranks,
                        "per_source_scores": scores,
                    }
                )

    results: list[SearchHit] = []
    for key, hit in merged.items():
        score = round(fused_scores[key], 6)
        sources_desc = ", ".join(
            f"{src}#{rk}" for src, rk in sorted(hit.per_source_ranks.items())
        )
        reasons = [*hit.reasons, f"RRF fused ({sources_desc}, k={k})"]
        results.append(hit.model_copy(update={"score": score, "reasons": reasons}))

    results.sort(key=lambda h: (-h.score, h.file_path, h.start_line))
    return results[:limit]
