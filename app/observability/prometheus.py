"""Low-cardinality Prometheus metrics registry for RepoIntel.

All labels are strictly bounded (method, route template, status, provider, backend,
category) — never user IDs, repository paths, run IDs, raw queries, or prompts.
"""

from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram


class ObservabilityMetrics:
    """Holds all bounded-label Prometheus metrics on an isolated CollectorRegistry."""

    def __init__(self, registry: CollectorRegistry | None = None) -> None:
        self.registry = registry or CollectorRegistry()

        # --- API metrics ---
        self.http_requests = Counter(
            "repointel_http_requests_total",
            "Total HTTP requests by method, route template, and status.",
            ["method", "route", "status"],
            registry=self.registry,
        )
        self.http_latency = Histogram(
            "repointel_http_request_duration_seconds",
            "HTTP request latency in seconds.",
            ["method", "route"],
            registry=self.registry,
        )
        self.http_errors = Counter(
            "repointel_http_errors_total",
            "Total HTTP 4xx/5xx error responses by route and error category.",
            ["route", "category"],
            registry=self.registry,
        )

        # --- Agent metrics ---
        self.agent_runs = Counter(
            "repointel_agent_runs_total",
            "Total agent runs by mode, engine, and stop_reason.",
            ["mode", "engine", "stop_reason"],
            registry=self.registry,
        )
        self.agent_run_duration = Histogram(
            "repointel_agent_run_duration_seconds",
            "End-to-end agent run duration in seconds.",
            ["mode", "engine"],
            registry=self.registry,
        )
        self.agent_failures = Counter(
            "repointel_agent_failures_total",
            "Total agent run failures by error category.",
            ["category"],
            registry=self.registry,
        )
        self.agent_retries = Counter(
            "repointel_agent_retries_total",
            "Total agent/LLM retries recorded.",
            ["stage"],
            registry=self.registry,
        )
        self.verifier_failures = Counter(
            "repointel_verifier_failures_total",
            "Total verifier rejections by verification status.",
            ["status"],
            registry=self.registry,
        )

        # --- LLM metrics ---
        self.llm_calls = Counter(
            "repointel_llm_calls_total",
            "Total LLM calls by provider and cache status.",
            ["provider", "cached"],
            registry=self.registry,
        )
        self.llm_duration = Histogram(
            "repointel_llm_duration_seconds",
            "LLM call latency in seconds.",
            ["provider"],
            registry=self.registry,
        )
        self.llm_tokens = Counter(
            "repointel_llm_tokens_total",
            "Total LLM tokens by provider and direction (input|output).",
            ["provider", "direction"],
            registry=self.registry,
        )
        self.llm_errors = Counter(
            "repointel_llm_errors_total",
            "Total LLM errors by provider and error category.",
            ["provider", "category"],
            registry=self.registry,
        )
        self.llm_retries = Counter(
            "repointel_llm_retries_total",
            "Total LLM transient retries by provider.",
            ["provider"],
            registry=self.registry,
        )
        self.llm_estimated_cost = Counter(
            "repointel_llm_estimated_cost_usd_total",
            "Cumulative estimated LLM API cost in USD.",
            ["provider"],
            registry=self.registry,
        )

        # --- Retrieval metrics ---
        self.retrieval_duration = Histogram(
            "repointel_retrieval_duration_seconds",
            "Retrieval operation duration in seconds.",
            ["stage", "backend"],
            registry=self.registry,
        )
        self.retrieval_candidates = Histogram(
            "repointel_retrieval_candidates",
            "Candidate count retrieved per stage.",
            ["stage"],
            buckets=(0, 1, 3, 5, 10, 20, 40, 80, 150),
            registry=self.registry,
        )
        self.retrieval_final_evidence = Histogram(
            "repointel_retrieval_final_evidence",
            "Final evidence count packed into ContextPackage.",
            buckets=(0, 1, 3, 5, 10, 15, 25, 50),
            registry=self.registry,
        )
        self.retrieval_empty = Counter(
            "repointel_retrieval_empty_total",
            "Total retrieval operations yielding zero candidates.",
            ["stage"],
            registry=self.registry,
        )
        self.rerank_duration = Histogram(
            "repointel_rerank_duration_seconds",
            "Cross-encoder reranking duration in seconds.",
            registry=self.registry,
        )
        self.retrieval_failures = Counter(
            "repointel_retrieval_failures_total",
            "Total retrieval failures by stage and category.",
            ["stage", "category"],
            registry=self.registry,
        )

        # --- Indexing metrics ---
        self.indexing_duration = Histogram(
            "repointel_indexing_duration_seconds",
            "Repository indexing duration in seconds.",
            registry=self.registry,
        )
        self.indexing_files = Counter(
            "repointel_indexing_files_total",
            "Files processed during indexing by outcome (discovered|parsed|skipped).",
            ["outcome"],
            registry=self.registry,
        )
        self.indexing_symbols = Counter(
            "repointel_indexing_symbols_total",
            "Total symbols extracted during indexing.",
            registry=self.registry,
        )
        self.indexing_chunks = Counter(
            "repointel_indexing_chunks_total",
            "Total chunks created during indexing.",
            registry=self.registry,
        )
        self.embedding_duration = Histogram(
            "repointel_embedding_duration_seconds",
            "Embedding generation duration in seconds.",
            ["provider"],
            registry=self.registry,
        )
        self.indexing_failures = Counter(
            "repointel_indexing_failures_total",
            "Total indexing failures by category.",
            ["category"],
            registry=self.registry,
        )

        # --- Infrastructure metrics ---
        self.db_errors = Counter(
            "repointel_db_errors_total",
            "Total database operation failures.",
            ["operation"],
            registry=self.registry,
        )
        self.db_duration = Histogram(
            "repointel_db_operation_duration_seconds",
            "Database operation duration in seconds.",
            ["operation"],
            registry=self.registry,
        )
        self.queue_depth = Gauge(
            "repointel_jobs_queue_depth",
            "Number of queued background jobs.",
            registry=self.registry,
        )
        self.active_runs = Gauge(
            "repointel_active_runs",
            "Number of queued or running ask/review runs.",
            registry=self.registry,
        )
        self.app_health = Gauge(
            "repointel_app_health",
            "Application readiness state (1=ready, 0=degraded).",
            registry=self.registry,
        )


_GLOBAL_METRICS = ObservabilityMetrics()


def get_metrics_registry() -> ObservabilityMetrics:
    """Return the process-wide bounded Prometheus metrics registry."""
    return _GLOBAL_METRICS
