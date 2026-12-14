"""Typed HTTPX client for the RepoIntel FastAPI service (/api/v1 + SSE)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx


@dataclass
class ApiClientError(Exception):
    """Structured error raised when an API call returns non-2xx status."""

    status_code: int
    code: str
    detail: str
    request_id: str = ""

    def __str__(self) -> str:
        req = f" [request_id={self.request_id}]" if self.request_id else ""
        return f"HTTP {self.status_code} ({self.code}): {self.detail}{req}"


@dataclass(frozen=True)
class SseEvent:
    """Single parsed Server-Sent Event frame."""

    id: str
    event: str
    data: dict[str, Any]


class RepoIntelApiClient:
    """Synchronous HTTP client wrapping all RepoIntel REST and SSE endpoints."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        api_key: str = "",
        *,
        timeout: float = 30.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key.strip()
        self.timeout = timeout
        self._external_client = http_client

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        hdr: dict[str, str] = {}
        if self.api_key:
            hdr["Authorization"] = f"Bearer {self.api_key}"
        if extra:
            hdr.update(extra)
        return hdr

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        expect_text: bool = False,
    ) -> Any:
        url = f"{self.base_url}{path}" if self._external_client is None else path
        clean_params = (
            {k: v for k, v in params.items() if v is not None} if params else None
        )
        try:
            if self._external_client is not None:
                resp = self._external_client.request(
                    method,
                    url,
                    json=json_body,
                    params=clean_params,
                    files=files,
                    data=data,
                    headers=self._headers(headers),
                )
            else:
                with httpx.Client(timeout=self.timeout) as client:
                    resp = client.request(
                        method,
                        url,
                        json=json_body,
                        params=clean_params,
                        files=files,
                        data=data,
                        headers=self._headers(headers),
                    )
        except httpx.RequestError as exc:
            raise ApiClientError(
                status_code=0,
                code="connection_error",
                detail=f"Cannot reach API at {self.base_url}: {exc}",
            ) from exc

        if resp.status_code >= 400:
            try:
                err = resp.json()
                raise ApiClientError(
                    status_code=resp.status_code,
                    code=str(err.get("code", "http_error")),
                    detail=str(err.get("detail", resp.text)),
                    request_id=str(err.get("request_id", "")),
                )
            except (ValueError, KeyError) as exc:
                raise ApiClientError(
                    status_code=resp.status_code,
                    code="http_error",
                    detail=resp.text[:300],
                ) from exc

        return resp.text if expect_text else resp.json()

    # --- Health & Meta ---
    def health_live(self) -> dict[str, Any]:
        return dict(self._request("GET", "/api/v1/health/live"))

    def health_ready(self) -> dict[str, Any]:
        return dict(self._request("GET", "/api/v1/health/ready"))

    def meta_providers(self) -> dict[str, Any]:
        return dict(self._request("GET", "/api/v1/meta/providers"))

    def usage(self) -> dict[str, Any]:
        return dict(self._request("GET", "/api/v1/usage"))

    def metrics(self) -> str:
        return str(self._request("GET", "/metrics", expect_text=True))

    # --- Repositories & Browsing ---
    def create_repo_git(
        self,
        *,
        url: str,
        ref: str | None = None,
        token: str | None = None,
        name: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        hdr = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        payload: dict[str, Any] = {"url": url}
        if ref:
            payload["ref"] = ref
        if token:
            payload["token"] = token
        if name:
            payload["name"] = name
        return dict(self._request("POST", "/api/v1/repositories", json_body=payload, headers=hdr))

    def upload_repo_zip(
        self,
        *,
        filename: str,
        content: bytes,
        name: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        hdr = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        data = {"name": name} if name else None
        return dict(
            self._request(
                "POST",
                "/api/v1/repositories/upload",
                files={"file": (filename, content, "application/zip")},
                data=data,
                headers=hdr,
            )
        )

    def list_repos(
        self, *, status: str | None = None, limit: int = 50, offset: int = 0
    ) -> dict[str, Any]:
        return dict(
            self._request(
                "GET",
                "/api/v1/repositories",
                params={"status": status, "limit": limit, "offset": offset},
            )
        )

    def get_repo(self, repo_id: str) -> dict[str, Any]:
        return dict(self._request("GET", f"/api/v1/repositories/{repo_id}"))

    def delete_repo(self, repo_id: str) -> dict[str, Any]:
        return dict(self._request("DELETE", f"/api/v1/repositories/{repo_id}"))

    def reindex_repo(self, repo_id: str, *, full: bool = False) -> dict[str, Any]:
        return dict(
            self._request(
                "POST", f"/api/v1/repositories/{repo_id}/reindex", json_body={"full": full}
            )
        )

    def list_files(
        self,
        repo_id: str,
        *,
        language: str | None = None,
        category: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        return dict(
            self._request(
                "GET",
                f"/api/v1/repositories/{repo_id}/files",
                params={
                    "language": language,
                    "category": category,
                    "limit": limit,
                    "offset": offset,
                },
            )
        )

    def get_file_content(
        self, repo_id: str, *, path: str, start_line: int = 1, end_line: int = 120
    ) -> dict[str, Any]:
        return dict(
            self._request(
                "GET",
                f"/api/v1/repositories/{repo_id}/files/content",
                params={"path": path, "start_line": start_line, "end_line": end_line},
            )
        )

    def get_repo_map(self, repo_id: str, *, token_budget: int = 1200) -> dict[str, Any]:
        return dict(
            self._request(
                "GET",
                f"/api/v1/repositories/{repo_id}/map",
                params={"token_budget": token_budget},
            )
        )

    def list_symbols(
        self,
        repo_id: str,
        *,
        q: str | None = None,
        language: str | None = None,
        symbol_type: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        return dict(
            self._request(
                "GET",
                f"/api/v1/repositories/{repo_id}/symbols",
                params={
                    "q": q or None,
                    "language": language or None,
                    "symbol_type": symbol_type or None,
                    "limit": limit,
                },
            )
        )

    def get_symbol_relations(
        self, repo_id: str, symbol_id: str, *, hops: int = 1, min_confidence: float = 0.0
    ) -> dict[str, Any]:
        return dict(
            self._request(
                "GET",
                f"/api/v1/repositories/{repo_id}/symbols/{symbol_id}/relations",
                params={"hops": hops, "min_confidence": min_confidence},
            )
        )

    def get_graph(
        self,
        repo_id: str,
        *,
        file_prefix: str | None = None,
        relationship_type: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        return dict(
            self._request(
                "GET",
                f"/api/v1/repositories/{repo_id}/graph",
                params={
                    "file_prefix": file_prefix or None,
                    "relationship_type": relationship_type or None,
                    "limit": limit,
                },
            )
        )

    # --- Search & Context ---
    def search(
        self,
        repo_id: str,
        *,
        query: str,
        k: int = 10,
        mode: str = "rrf",
        language: str | None = None,
        file_prefix: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"query": query, "k": k, "mode": mode}
        if language:
            payload["language"] = language
        if file_prefix:
            payload["file_prefix"] = file_prefix
        return dict(
            self._request("POST", f"/api/v1/repositories/{repo_id}/search", json_body=payload)
        )

    def build_context(
        self, repo_id: str, *, query: str, token_budget: int = 3000
    ) -> dict[str, Any]:
        return dict(
            self._request(
                "POST",
                f"/api/v1/repositories/{repo_id}/context",
                json_body={"query": query, "token_budget": token_budget},
            )
        )

    # --- Runs, SSE Events, Evidence, Trace ---
    def create_run(
        self,
        repo_id: str,
        *,
        task_type: str,
        query: str,
        mode: str,
        engine: str,
        provider: str | None = None,
        budget_tokens: int | None = None,
        allow_cloud: bool = False,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        hdr = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        payload: dict[str, Any] = {
            "task_type": task_type,
            "query": query,
            "mode": mode,
            "engine": engine,
            "allow_cloud": allow_cloud,
        }
        if provider:
            payload["provider"] = provider
        if budget_tokens:
            payload["budget_tokens"] = budget_tokens
        return dict(
            self._request(
                "POST",
                f"/api/v1/repositories/{repo_id}/runs",
                json_body=payload,
                headers=hdr,
            )
        )

    def list_runs(
        self, *, repository_id: str | None = None, status: str | None = None, limit: int = 50
    ) -> dict[str, Any]:
        return dict(
            self._request(
                "GET",
                "/api/v1/runs",
                params={"repository_id": repository_id, "status": status, "limit": limit},
            )
        )

    def get_run(self, run_id: str) -> dict[str, Any]:
        return dict(self._request("GET", f"/api/v1/runs/{run_id}"))

    def get_run_evidence(self, run_id: str) -> list[dict[str, Any]]:
        return list(self._request("GET", f"/api/v1/runs/{run_id}/evidence"))

    def get_run_trace(self, run_id: str) -> dict[str, Any]:
        return dict(self._request("GET", f"/api/v1/runs/{run_id}/trace"))

    def cancel_run(self, run_id: str) -> dict[str, Any]:
        return dict(self._request("POST", f"/api/v1/runs/{run_id}/cancel"))

    def resume_run(self, run_id: str) -> dict[str, Any]:
        return dict(self._request("POST", f"/api/v1/runs/{run_id}/resume"))

    def stream_run_events(
        self, run_id: str, *, last_event_id: str | None = None
    ) -> Iterator[SseEvent]:
        """Yield parsed ``SseEvent`` items from ``GET /api/v1/runs/{run_id}/events``."""
        hdr = self._headers({"Last-Event-ID": last_event_id} if last_event_id else None)
        path = f"/api/v1/runs/{run_id}/events"

        def _parse_lines(lines: Iterator[str]) -> Iterator[SseEvent]:
            ev_id, ev_name, ev_data = "", "message", ""
            for raw in lines:
                line = raw.rstrip("\r\n")
                if line.startswith(":"):
                    continue
                if line == "":
                    if ev_data:
                        try:
                            parsed = json.loads(ev_data)
                        except ValueError:
                            parsed = {"raw": ev_data}
                        yield SseEvent(id=ev_id, event=ev_name, data=parsed)
                    ev_id, ev_name, ev_data = "", "message", ""
                elif line.startswith("id:"):
                    ev_id = line[3:].strip()
                elif line.startswith("event:"):
                    ev_name = line[6:].strip()
                elif line.startswith("data:"):
                    ev_data += line[5:].strip()

        try:
            if self._external_client is not None:
                with self._external_client.stream("GET", path, headers=hdr) as resp:
                    if resp.status_code >= 400:
                        raise ApiClientError(resp.status_code, "sse_error", resp.read().decode())
                    yield from _parse_lines(resp.iter_lines())
            else:
                with (
                    httpx.Client(timeout=None) as client,
                    client.stream("GET", f"{self.base_url}{path}", headers=hdr) as resp,
                ):
                    if resp.status_code >= 400:
                        raise ApiClientError(resp.status_code, "sse_error", resp.read().decode())
                    yield from _parse_lines(resp.iter_lines())
        except httpx.RequestError as exc:
            raise ApiClientError(
                status_code=0,
                code="connection_error",
                detail=f"Cannot reach API stream at {self.base_url}: {exc}",
            ) from exc

    # --- Jobs & Admin Evals ---
    def list_jobs(self, *, repository_id: str | None = None, limit: int = 50) -> dict[str, Any]:
        return dict(
            self._request(
                "GET", "/api/v1/jobs", params={"repository_id": repository_id, "limit": limit}
            )
        )

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        return dict(self._request("POST", f"/api/v1/jobs/{job_id}/cancel"))

    def list_eval_datasets(self) -> list[dict[str, Any]]:
        return list(self._request("GET", "/api/v1/evals/datasets"))

    def start_eval_run(self, *, dataset: str, mode: str) -> dict[str, Any]:
        return dict(
            self._request(
                "POST", "/api/v1/evals/runs", json_body={"dataset": dataset, "mode": mode}
            )
        )

    def get_eval_run(self, eval_run_id: str) -> dict[str, Any]:
        return dict(self._request("GET", f"/api/v1/evals/runs/{eval_run_id}"))
