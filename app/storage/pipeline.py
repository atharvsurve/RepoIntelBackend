"""Full and incremental indexing pipelines (Scanner -> Parser -> SQLite -> FAISS -> Graph)."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

from app.chunking import chunk_file
from app.config import Settings
from app.embeddings import (
    PineconeVectorStore,
    create_embedding_provider,
    default_repo_namespace,
    populate_embedding_cache,
    rebuild_faiss_index,
    sync_embeddings_and_faiss,
    upsert_chunks_for_files,
)
from app.embeddings.vector_store import store_chunks
from app.graph import build_dependency_graph
from app.logging_config import get_logger
from app.models.chunking import CodeChunk
from app.models.parsing import ParseResult
from app.models.repository import ScannedFile, ScanResult
from app.parsing import parse_file
from app.repository import scan_repository
from app.storage.sqlite_store import SQLiteStore

if TYPE_CHECKING:
    from app.runtime import AppContext

logger = get_logger("storage.pipeline")


class IndexCancelledError(RuntimeError):
    """Raised when an indexing job is cooperatively cancelled."""


def _check_progress(
    progress_callback: Callable[[int, str], None] | None,
    cancel_check: Callable[[], bool] | None,
    pct: int,
    stage: str,
) -> None:
    if cancel_check is not None and cancel_check():
        raise IndexCancelledError(f"Indexing cancelled during '{stage}'.")
    if progress_callback is not None:
        progress_callback(pct, stage)


class IncrementalIndexReport(BaseModel):
    """Summary of changes applied during an indexing run."""

    mode: Literal["full", "incremental"]
    added: list[str] = Field(default_factory=list)
    modified: list[str] = Field(default_factory=list)
    deleted: list[str] = Field(default_factory=list)
    renamed: list[tuple[str, str]] = Field(default_factory=list)
    unchanged: int = 0
    cache_hits: int = 0
    newly_embedded: int = 0
    total_vectors: int = 0


def resolve_data_dir(repo_root: Path, settings: Settings) -> Path:
    """Resolve index storage directory inside ``repo_root`` or absolute ``settings.data_dir``."""
    data_dir = settings.data_dir
    return data_dir if data_dir.is_absolute() else repo_root / data_dir


def resolve_db_path(repo_root: Path, settings: Settings) -> Path:
    """Resolve SQLite database path inside ``settings.data_dir``."""
    return resolve_data_dir(repo_root, settings) / settings.db_filename


def resolve_faiss_path(repo_root: Path, settings: Settings) -> Path:
    """Resolve derived FAISS index path inside ``settings.data_dir``."""
    return resolve_data_dir(repo_root, settings) / settings.faiss_filename


def resolve_vector_backend(settings: Settings) -> Literal["pinecone", "faiss"]:
    """Choose active vector backend ('auto' selects Pinecone only when key + allow_cloud)."""
    if settings.vector_backend == "faiss":
        return "faiss"
    if settings.vector_backend == "pinecone":
        return "pinecone"
    if (
        settings.allow_cloud
        and (settings.pinecone_api_key or os.getenv("PINECONE_API_KEY"))
        and settings.embedding_provider != "hash"
    ):
        return "pinecone"
    return "faiss"


def index_repository_basic(
    repo_root: Path | str,
    settings: Settings | None = None,
) -> tuple[ScanResult, dict[str, int | str | None]]:
    """Scan, parse, and persist repository files, symbols, imports, and FTS5 entries."""
    cfg = settings or Settings()
    root = Path(repo_root).resolve()
    scan_result = scan_repository(root, cfg)

    bundles: list[tuple] = []
    for scanned in scan_result.files:
        text = scanned.absolute_path.read_text(encoding="utf-8", errors="replace")
        parsed: ParseResult = parse_file(scanned.relative_path, scanned.language, text)
        bundles.append((scanned, parsed, text))

    store = SQLiteStore(resolve_db_path(root, cfg))
    store.replace_repository_snapshot(scan_result.repository, bundles)
    stats = store.get_stats()
    logger.info("Indexed repository (SQLite/FTS5) %s: %s", root, stats)
    return scan_result, stats


def index_repository(
    repo_root: Path | str,
    settings: Settings | None = None,
    build_vectors: bool = True,
    *,
    app_context: AppContext | None = None,
    progress_callback: Callable[[int, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[ScanResult, dict[str, int | str | None]]:
    """Run a full indexing pass including chunks, embeddings, FAISS, and graph resolution."""
    cfg = settings or Settings()
    root = Path(repo_root).resolve()
    _check_progress(progress_callback, cancel_check, 20, "scanning")
    scan_result = scan_repository(root, cfg)

    bundles: list[tuple] = []
    all_chunks: list[CodeChunk] = []
    for scanned in scan_result.files:
        text = scanned.absolute_path.read_text(encoding="utf-8", errors="replace")
        parsed: ParseResult = parse_file(scanned.relative_path, scanned.language, text)
        bundles.append((scanned, parsed, text))
        all_chunks.extend(chunk_file(scanned.relative_path, scanned.language, text, parsed))

    store = SQLiteStore(resolve_db_path(root, cfg))
    store.replace_repository_snapshot(scan_result.repository, bundles)
    build_dependency_graph(store, persist_resolutions=True)

    if build_vectors:
        backend = resolve_vector_backend(cfg)
        if backend == "pinecone" and not cfg.allow_cloud:
            raise RuntimeError(
                "Pinecone vector backend requires --allow-cloud (or REPOINTEL_ALLOW_CLOUD=true); "
                "or use --vector-backend faiss for local-only storage."
            )
        provider = (
            app_context.get_embedding_provider(cfg)
            if app_context is not None
            else create_embedding_provider(cfg)
        )
        if backend == "pinecone":
            files = store.get_all_files()
            file_id_map = {str(f["relative_path"]): int(f["id"]) for f in files}
            store_chunks(store, all_chunks, file_id_map)
            cache_hits, newly_embedded = populate_embedding_cache(store, provider, all_chunks)
            ns = cfg.pinecone_namespace or default_repo_namespace(root)
            pc_store = PineconeVectorStore(store, provider, namespace=ns, settings=cfg)
            total_vectors = pc_store.sync_chunks(all_chunks)
            logger.info(
                "Pinecone sync complete: %d chunks (%d cache hits, %d embedded, %d upserted)",
                len(all_chunks),
                cache_hits,
                newly_embedded,
                total_vectors,
            )
        else:
            faiss_path = resolve_faiss_path(root, cfg)
            faiss_path.parent.mkdir(parents=True, exist_ok=True)
            cache_hits, newly_embedded, total_vectors = sync_embeddings_and_faiss(
                store, provider, all_chunks, faiss_path
            )
            logger.info(
                "FAISS sync complete: %d chunks (%d cache hits, %d embedded, %d vectors)",
                len(all_chunks),
                cache_hits,
                newly_embedded,
                total_vectors,
            )

    t0_idx = time.perf_counter()
    stats = store.get_stats()
    try:
        from app.observability import get_metrics_registry

        m = get_metrics_registry()
        m.indexing_files.labels(outcome="discovered").inc(
            len(scan_result.files) + len(scan_result.skipped)
        )
        m.indexing_files.labels(outcome="parsed").inc(len(scan_result.files))
        m.indexing_files.labels(outcome="skipped").inc(len(scan_result.skipped))
        m.indexing_symbols.inc(int(stats.get("symbols") or 0))
        m.indexing_chunks.inc(int(stats.get("chunks") or 0))
        m.indexing_duration.observe(time.perf_counter() - t0_idx)
    except Exception:  # noqa: BLE001
        pass
    return scan_result, stats


def index_repository_incremental(
    repo_root: Path | str,
    settings: Settings | None = None,
    *,
    build_vectors: bool = True,
    force_full: bool = False,
    app_context: AppContext | None = None,
    progress_callback: Callable[[int, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[ScanResult, IncrementalIndexReport, dict[str, int | str | None]]:
    """Incrementally index added, modified, renamed, and deleted files by SHA-256 hash."""
    cfg = settings or Settings()
    root = Path(repo_root).resolve()
    db_path = resolve_db_path(root, cfg)
    faiss_path = resolve_faiss_path(root, cfg)
    store = SQLiteStore(db_path)

    existing_files = store.get_all_files()
    existing_stats = store.get_stats()
    same_repo = existing_stats.get("root_path") == str(root)

    if force_full or not existing_files or not same_repo:
        _check_progress(progress_callback, cancel_check, 15, "scanning")
        scan_result, stats = index_repository(
            root,
            cfg,
            build_vectors=build_vectors,
            app_context=app_context,
            progress_callback=progress_callback,
            cancel_check=cancel_check,
        )
        _check_progress(progress_callback, cancel_check, 100, "ready")
        report = IncrementalIndexReport(
            mode="full",
            added=[f.relative_path for f in scan_result.files],
            total_vectors=int(stats.get("chunks") or 0) if build_vectors else 0,
        )
        return scan_result, report, stats

    _check_progress(progress_callback, cancel_check, 15, "scanning")
    scan_result = scan_repository(root, cfg)
    old_by_path: dict[str, str] = {
        str(r["relative_path"]): str(r["sha256"]) for r in existing_files
    }
    new_by_path: dict[str, ScannedFile] = {f.relative_path: f for f in scan_result.files}

    unchanged_files: list[ScannedFile] = []
    modified_files: list[ScannedFile] = []
    candidate_added: list[ScannedFile] = []

    for rel, scanned in new_by_path.items():
        if rel not in old_by_path:
            candidate_added.append(scanned)
        elif old_by_path[rel] != scanned.sha256:
            modified_files.append(scanned)
        else:
            unchanged_files.append(scanned)

    candidate_deleted = [rel for rel in old_by_path if rel not in new_by_path]

    # Detect renames/moves by matching SHA-256 hashes between deleted and newly added files
    deleted_by_hash: dict[str, list[str]] = {}
    for old_rel in candidate_deleted:
        deleted_by_hash.setdefault(old_by_path[old_rel], []).append(old_rel)

    renamed: list[tuple[str, str]] = []
    added_files: list[ScannedFile] = []
    renamed_targets: list[ScannedFile] = []
    renamed_old_paths: set[str] = set()

    for scanned in candidate_added:
        matching_old = deleted_by_hash.get(scanned.sha256)
        if matching_old:
            old_rel = matching_old.pop(0)
            renamed.append((old_rel, scanned.relative_path))
            renamed_old_paths.add(old_rel)
            renamed_targets.append(scanned)
        else:
            added_files.append(scanned)

    deleted_paths = [p for p in candidate_deleted if p not in renamed_old_paths]
    to_parse = [*added_files, *modified_files, *renamed_targets]

    parsed_bundles: list[tuple[ScannedFile, ParseResult, str]] = []
    new_chunks: list[CodeChunk] = []
    _check_progress(progress_callback, cancel_check, 50, "parsing")
    for scanned in to_parse:
        text = scanned.absolute_path.read_text(encoding="utf-8", errors="replace")
        parsed = parse_file(scanned.relative_path, scanned.language, text)
        parsed_bundles.append((scanned, parsed, text))
        new_chunks.extend(chunk_file(scanned.relative_path, scanned.language, text, parsed))

    removed_or_changed = [
        *deleted_paths,
        *renamed_old_paths,
        *(f.relative_path for f in modified_files),
        *(f.relative_path for f in added_files),
        *(f.relative_path for f in renamed_targets),
    ]

    with store.connect() as conn:
        repo_id = store._upsert_repository(conn, scan_result.repository)
        store.delete_files_by_paths(conn, repo_id, [*deleted_paths, *renamed_old_paths])
        for scanned in unchanged_files:
            store.update_unchanged_file_meta(conn, repo_id, scanned)
        for scanned, parsed, text in parsed_bundles:
            store.insert_file_bundle(conn, repo_id, scanned, parsed, text)
        conn.execute(
            "INSERT OR REPLACE INTO index_metadata(key, value) VALUES ('last_indexed_at', ?)",
            (datetime.now(UTC).isoformat(),),
        )

    anything_changed = bool(to_parse or deleted_paths or renamed)
    _check_progress(progress_callback, cancel_check, 70, "graph")
    if anything_changed:
        build_dependency_graph(store, persist_resolutions=True)

    cache_hits = 0
    newly_embedded = 0
    total_vectors = 0

    if build_vectors:
        _check_progress(progress_callback, cancel_check, 85, "embedding")
        backend = resolve_vector_backend(cfg)
        if backend == "pinecone" and not cfg.allow_cloud:
            raise RuntimeError(
                "Pinecone vector backend requires --allow-cloud (or REPOINTEL_ALLOW_CLOUD=true); "
                "or use --vector-backend faiss for local-only storage."
            )
        provider = (
            app_context.get_embedding_provider(cfg)
            if app_context is not None
            else create_embedding_provider(cfg)
        )
        file_id_map = {str(f["relative_path"]): int(f["id"]) for f in store.get_all_files()}
        if backend == "pinecone":
            if anything_changed:
                with store.connect() as conn:
                    placeholders = ",".join("?" for _ in removed_or_changed)
                    old_chunk_ids = [
                        str(r["id"])
                        for r in conn.execute(
                            f"SELECT id FROM chunks WHERE file_path IN ({placeholders})",
                            removed_or_changed,
                        ).fetchall()
                    ] if removed_or_changed else []
                upsert_chunks_for_files(store, removed_or_changed, new_chunks, file_id_map)
                cache_hits, newly_embedded = populate_embedding_cache(store, provider, new_chunks)
                ns = cfg.pinecone_namespace or default_repo_namespace(root)
                pc_store = PineconeVectorStore(store, provider, namespace=ns, settings=cfg)
                total_vectors = pc_store.sync_chunks(new_chunks, deleted_ids=old_chunk_ids)
            else:
                total_vectors = int(store.get_stats().get("chunks") or 0)
        elif anything_changed:
            upsert_chunks_for_files(store, removed_or_changed, new_chunks, file_id_map)
            cache_hits, newly_embedded = populate_embedding_cache(store, provider, new_chunks)
            total_vectors = rebuild_faiss_index(store, provider, faiss_path)
        elif not faiss_path.is_file():
            total_vectors = rebuild_faiss_index(store, provider, faiss_path)
        else:
            total_vectors = int(store.get_stats().get("chunks") or 0)

    stats = store.get_stats()
    report = IncrementalIndexReport(
        mode="incremental",
        added=[f.relative_path for f in added_files],
        modified=[f.relative_path for f in modified_files],
        deleted=deleted_paths,
        renamed=renamed,
        unchanged=len(unchanged_files),
        cache_hits=cache_hits,
        newly_embedded=newly_embedded,
        total_vectors=total_vectors,
    )
    logger.info(
        "Incremental index %s: +%d ~%d -%d ->%d (unchanged=%d)",
        root,
        len(report.added),
        len(report.modified),
        len(report.deleted),
        len(report.renamed),
        report.unchanged,
    )
    return scan_result, report, stats
