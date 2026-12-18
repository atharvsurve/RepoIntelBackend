"""Application configuration backed by pydantic-settings."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    """Runtime settings for the Repository Intelligence Engine.

    Reads ``REPOINTEL_``-prefixed variables as well as standard ``PINECONE_API_KEY``
    and ``GEMINI_API_KEY`` / ``GOOGLE_API_KEY`` from environment variables or ``.env``.
    """

    model_config = SettingsConfigDict(
        env_prefix="REPOINTEL_",
        env_file=(_ROOT_ENV, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Storage & runtime
    data_dir: Path = Field(
        default=Path(".repointel"),
        description="Directory where SQLite and FAISS indices are stored.",
    )
    db_filename: str = Field(default="index.db", description="SQLite database filename.")
    faiss_filename: str = Field(default="vectors.faiss", description="FAISS index filename.")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO",
        description="Standard library logging verbosity.",
    )

    # Scanning
    max_file_size_bytes: int = Field(
        default=1_048_576,
        ge=1024,
        description="Maximum file size (1 MiB default) to read and index.",
    )
    respect_gitignore: bool = Field(default=True, description="Honor .gitignore rules.")
    respect_agentignore: bool = Field(default=True, description="Honor .agentignore rules.")

    # Embeddings & Vector Storage
    embedding_provider: Literal["fastembed", "hash"] = Field(
        default="fastembed",
        description="Embedding backend ('fastembed' local ONNX or 'hash' test fallback).",
    )
    embedding_model: str = Field(
        default="BAAI/bge-small-en-v1.5",
        description="Default local embedding model name.",
    )
    embedding_batch_size: int = Field(default=32, ge=1, le=512)
    embedding_max_retries: int = Field(default=2, ge=0, le=10)
    vector_backend: Literal["auto", "pinecone", "faiss"] = Field(
        default="auto",
        description="Vector backend ('auto' uses Pinecone when allow_cloud & key set, else FAISS).",
    )
    allow_cloud: bool = Field(
        default=False,
        description="Explicit opt-in required before sending data/vectors to Gemini or Pinecone.",
    )
    pinecone_api_key: str | None = Field(
        default=None,
        repr=False,
        validation_alias=AliasChoices("repointel_pinecone_api_key", "pinecone_api_key"),
    )
    pinecone_index_name: str = Field(
        default="repointel",
        validation_alias=AliasChoices("repointel_pinecone_index_name", "pinecone_index_name"),
    )
    pinecone_cloud: str = Field(
        default="aws",
        validation_alias=AliasChoices("repointel_pinecone_cloud", "pinecone_cloud"),
    )
    pinecone_region: str = Field(
        default="us-east-1",
        validation_alias=AliasChoices("repointel_pinecone_region", "pinecone_region"),
    )
    pinecone_namespace: str | None = Field(
        default=None,
        validation_alias=AliasChoices("repointel_pinecone_namespace", "pinecone_namespace"),
    )
    rrf_k: int = Field(default=60, ge=1, description="Reciprocal Rank Fusion constant k.")
    enable_reranker: bool = Field(
        default=False,
        description="Enable optional local cross-encoder reranking after RRF.",
    )
    reranker_model: str = Field(
        default="Xenova/ms-marco-MiniLM-L-6-v2",
        description="Optional local cross-encoder model for reranking.",
    )

    # Graph & Repo Map
    graph_max_hops: int = Field(default=2, ge=1, le=4)
    graph_min_confidence: float = Field(default=0.6, ge=0.0, le=1.0)
    graph_edge_weights: dict[str, float] = Field(
        default_factory=lambda: {
            "implements": 0.95,
            "inherits": 0.90,
            "calls": 0.88,
            "tests": 0.70,
            "contains": 0.70,
            "imports": 0.50,
        }
    )
    graph_per_type_caps: dict[str, int] = Field(
        default_factory=lambda: {
            "calls": 8,
            "implements": 4,
            "inherits": 4,
            "tests": 4,
            "contains": 3,
            "imports": 2,
        }
    )
    include_tests_in_rank: bool = Field(
        default=False,
        description="Include test files in main PageRank repo-map ranking.",
    )
    max_related_tests: int = Field(default=5, ge=1, le=20)
    repo_map_token_budget: int = Field(default=800, ge=100)

    # Context Assembly & Budgets
    context_token_budget: int = Field(default=6000, ge=500)
    per_call_context_budget: int = Field(default=3000, ge=400)
    token_safety_margin: float = Field(
        default=0.15,
        ge=0.0,
        le=0.5,
        description="Reserve fraction of token budget to account for cross-LLM tokenizer variance.",
    )
    agents_md_max_tokens: int = Field(default=600, ge=0)
    tiktoken_encoding: str = Field(default="cl100k_base")

    # LLM Providers & Reliability
    llm_provider: Literal["gemini", "openrouter", "ollama", "fake"] = Field(default="ollama")
    ollama_base_url: str = Field(default="http://localhost:11434")
    ollama_model: str = Field(default="qwen2.5-coder:7b")
    ollama_timeout_seconds: float = Field(default=60.0, gt=0.0)
    gemini_model: str = Field(default="gemini-2.5-flash")
    gemini_timeout_seconds: float = Field(default=60.0, gt=0.0)
    gemini_api_key: str | None = Field(
        default=None,
        repr=False,
        validation_alias=AliasChoices(
            "repointel_gemini_api_key",
            "gemini_api_key",
            "google_api_key",
        ),
    )
    openrouter_base_url: str = Field(default="https://openrouter.ai/api/v1")
    openrouter_model: str = Field(
        default="google/gemini-2.5-flash",
        validation_alias=AliasChoices("repointel_openrouter_model", "openrouter_model"),
    )
    openrouter_timeout_seconds: float = Field(default=60.0, gt=0.0)
    openrouter_api_key: str | None = Field(
        default=None,
        repr=False,
        validation_alias=AliasChoices("repointel_openrouter_api_key", "openrouter_api_key"),
    )
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_cache_enabled: bool = Field(default=False)

    # Cloud pricing (USD per 1M tokens; local providers cost $0.0)
    cloud_input_price_per_1m: dict[str, float] = Field(
        default_factory=lambda: {"gemini-2.5-flash": 0.15, "gemini-2.5-pro": 1.25}
    )
    cloud_output_price_per_1m: dict[str, float] = Field(
        default_factory=lambda: {"gemini-2.5-flash": 0.60, "gemini-2.5-pro": 10.00}
    )

    # Agentic Budgets & Observability
    max_run_tokens: int = Field(default=24_000, ge=500)
    budget_soft_limit_ratio: float = Field(default=0.80, ge=0.5, le=0.99)
    agent_token_shares: dict[str, float] = Field(
        default_factory=lambda: {
            "router": 0.05,
            "planner": 0.15,
            "retriever": 0.30,
            "analyst": 0.35,
            "verifier": 0.15,
        }
    )
    max_run_cost_usd: float = Field(default=0.25, ge=0.0)
    max_run_seconds: float = Field(default=120.0, gt=0.0)
    verifier_max_attempts: int = Field(default=2, ge=1, le=5)
    retriever_max_loop_steps: int = Field(default=5, ge=1, le=20)
    langgraph_recursion_limit: int = Field(default=40, ge=10, le=200)
    trace_subdir: str = Field(default="traces")

    # Tools & Guardrails
    tool_max_lines: int = Field(default=120, ge=10)
    tool_max_tokens: int = Field(default=1200, ge=100)
    max_tool_calls: int = Field(default=8, ge=1)
    max_repeated_tool_calls: int = Field(default=1, ge=1)
    max_query_chars: int = Field(default=4000, ge=50)

    # Evals & CI Gates
    eval_min_safety_rate: float = Field(default=1.0, ge=0.0, le=1.0)
    eval_min_citation_validity: float = Field(default=0.90, ge=0.0, le=1.0)
    eval_judge_enabled: bool = Field(default=False)
    eval_judge_model: str = Field(default="qwen2.5-coder:7b")

    # FastAPI Service, Auth, Quotas & Ingestion Limits
    env: Literal["dev", "prod"] = Field(
        default="dev",
        description="Runtime environment ('dev' or 'prod').",
    )
    api_host: str = Field(default="127.0.0.1")
    api_port: int = Field(default=8000, ge=1, le=65535)
    storage_root: Path = Field(
        default=Path("data"),
        description="Root directory for isolated API workspaces and app.db.",
    )
    app_db_path: Path | None = Field(
        default=None,
        description="Optional override for the app SQLite DB path (defaults to data/app.db).",
    )
    auth_disabled: bool = Field(
        default=False,
        description="Disable Bearer auth (allowed ONLY when env == 'dev').",
    )
    allow_local_paths: bool = Field(
        default=False,
        description="Allow adding local filesystem paths as repositories (dev only).",
    )
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )
    cors_allow_credentials: bool = Field(default=False)
    max_request_body_bytes: int = Field(default=25 * 1024 * 1024, ge=1024)
    request_timeout_seconds: float = Field(default=60.0, gt=0.0)
    embedded_worker: bool = Field(default=True)
    worker_poll_interval_seconds: float = Field(default=0.25, gt=0.0)
    retention_days: int = Field(default=30, ge=1)
    git_allowed_hosts: list[str] = Field(default_factory=list)
    git_clone_timeout_seconds: float = Field(default=60.0, gt=0.0)
    git_max_clone_bytes: int = Field(default=100 * 1024 * 1024, ge=1024)
    zip_max_files: int = Field(default=5000, ge=1)
    zip_max_uncompressed_bytes: int = Field(default=100 * 1024 * 1024, ge=1024)
    zip_max_compression_ratio: float = Field(default=100.0, gt=1.0)
    quota_max_concurrent_runs: int = Field(default=3, ge=1)
    quota_max_runs_per_day: int = Field(default=100, ge=1)
    quota_max_tokens_per_day: int = Field(default=500_000, ge=1000)

    # Multi-tenant SaaS, Supabase Auth, Postgres, Redis & Object Storage
    supabase_url: str | None = Field(default=None, alias="SUPABASE_URL")
    supabase_anon_key: str | None = Field(default=None, alias="SUPABASE_ANON_KEY")
    supabase_service_role_key: str | None = Field(
        default=None, alias="SUPABASE_SERVICE_ROLE_KEY"
    )
    supabase_jwt_secret: str | None = Field(default=None, alias="SUPABASE_JWT_SECRET")
    supabase_jwt_audience: str = Field(default="authenticated")
    supabase_jwt_issuer: str | None = Field(default=None)
    database_url: str | None = Field(default=None, alias="DATABASE_URL")
    redis_url: str | None = Field(default=None, alias="REDIS_URL")
    object_store_backend: Literal["local", "s3"] = Field(default="local")
    object_store_bucket: str | None = Field(default=None)

    # Observability & OpenTelemetry
    observability_enabled: bool = Field(default=True)
    observability_sqlite_enabled: bool = Field(default=True)
    observability_jsonl_enabled: bool = Field(default=True)
    prometheus_enabled: bool = Field(default=True)
    otel_enabled: bool = Field(default=False)
    otel_exporter_otlp_endpoint: str | None = Field(default=None)
    otel_service_name: str = Field(default="repointel")
    otel_export_timeout: float = Field(default=5.0, gt=0.0)
    observability_log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO"
    )


def validate_startup_config(settings: Settings) -> None:
    """Fail fast on unsafe production or misconfigured cloud settings."""
    if settings.auth_disabled and settings.env != "dev":
        raise ValueError("REPOINTEL_AUTH_DISABLED=true is only allowed when REPOINTEL_ENV=dev.")
    if settings.allow_local_paths and settings.env != "dev":
        raise ValueError("REPOINTEL_ALLOW_LOCAL_PATHS=true is only allowed when REPOINTEL_ENV=dev.")
    if "*" in settings.cors_origins and settings.cors_allow_credentials:
        raise ValueError("Wildcard CORS origin '*' cannot be combined with allow_credentials=True.")
    if settings.allow_cloud:
        has_any_key = bool(
            settings.gemini_api_key or settings.openrouter_api_key or settings.pinecone_api_key
        )
        if not has_any_key:
            raise ValueError(
                "REPOINTEL_ALLOW_CLOUD=true requires at least one cloud API key "
                "(GEMINI_API_KEY, OPENROUTER_API_KEY, or PINECONE_API_KEY)."
            )


def get_settings(**overrides: object) -> Settings:
    """Create a Settings instance with optional keyword overrides."""
    return Settings(**overrides)  # type: ignore[arg-type]
