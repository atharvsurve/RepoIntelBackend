"""Safe Git URL validation (SSRF/credential/scheme checks) and shallow cloning.

Runs ``git`` via subprocess argument lists with ``GIT_TERMINAL_PROMPT=0``,
hooks/fsmonitor disabled, shallow depth, cooperative cancellation, size cap,
and single-use token injection without storing credentials in URLs or logs.
"""

from __future__ import annotations

import ipaddress
import os
import socket
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx

from app.infra.storage import WorkspaceStorage


class GitSecurityError(ValueError):
    """Raised when a Git URL or clone violates SSRF, scheme, or size rules."""


@dataclass(frozen=True)
class GitCloneResult:
    """Resolved Git metadata after a safe clone."""

    commit_sha: str
    branch: str
    size_bytes: int


class GitClient(Protocol):
    """Protocol for safe repository cloning."""

    def clone(
        self,
        url: str,
        dest_dir: Path,
        *,
        ref: str | None = None,
        token: str | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> GitCloneResult:
        """Clone ``url`` into ``dest_dir`` safely and return commit/branch info."""
        ...


def _is_forbidden_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def strip_url_credentials(url: str) -> str:
    """Return URL without any userinfo for safe persistence/logging."""
    parsed = urlparse(url)
    host = parsed.hostname or ""
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme}://{host}{port}{parsed.path}"


def validate_git_url(
    url: str,
    *,
    allowed_hosts: list[str] | tuple[str, ...] = (),
    resolver: Callable[..., list[Any]] = socket.getaddrinfo,
) -> str:
    """Validate HTTPS scheme, absence of embedded credentials, allowlist, and SSRF."""
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() != "https":
        raise GitSecurityError(f"Only https:// Git URLs are allowed (got '{parsed.scheme}').")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise GitSecurityError("Embedded credentials in Git URLs are not allowed.")
    host = parsed.hostname
    if not host:
        raise GitSecurityError("Git URL is missing a valid hostname.")
    if allowed_hosts and host.lower() not in {h.lower() for h in allowed_hosts}:
        raise GitSecurityError(f"Git host '{host}' is not in git_allowed_hosts.")

    # Direct IP literal check
    try:
        if _is_forbidden_ip(host):
            raise GitSecurityError(f"Blocked private/reserved IP address '{host}'.")
    except ValueError:
        pass

    # DNS resolution check (blocks DNS names resolving to private/loopback/metadata IPs)
    try:
        addrs = resolver(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise GitSecurityError(f"Failed to resolve Git host '{host}'.") from exc
    if not addrs:
        raise GitSecurityError(f"No DNS addresses resolved for '{host}'.")
    for item in addrs:
        sockaddr = item[4]
        ip_str = str(sockaddr[0]).split("%", 1)[0]
        if _is_forbidden_ip(ip_str):
            raise GitSecurityError(
                f"Git host '{host}' resolves to forbidden IP address '{ip_str}'."
            )
    return parsed.geturl()


def check_url_redirects(
    url: str,
    *,
    allowed_hosts: list[str] | tuple[str, ...] = (),
    resolver: Callable[..., list[Any]] = socket.getaddrinfo,
    max_redirects: int = 3,
) -> str:
    """Follow HTTP redirects manually and re-validate every hop against SSRF rules."""
    current = validate_git_url(url, allowed_hosts=allowed_hosts, resolver=resolver)
    with httpx.Client(follow_redirects=False, timeout=5.0) as client:
        for _ in range(max_redirects):
            try:
                resp = client.head(current)
            except httpx.HTTPError:
                return current
            if resp.status_code in {301, 302, 303, 307, 308}:
                loc = resp.headers.get("location")
                if not loc:
                    break
                current = validate_git_url(loc, allowed_hosts=allowed_hosts, resolver=resolver)
                continue
            return current
    return current


class SafeGitClient:
    """Subprocess Git client enforcing SSRF, timeout, size cap, and token redaction."""

    def __init__(
        self,
        *,
        allowed_hosts: list[str] | tuple[str, ...] = (),
        timeout_seconds: float = 60.0,
        max_clone_bytes: int = 100 * 1024 * 1024,
        resolver: Callable[..., list[Any]] = socket.getaddrinfo,
        verify_redirects: bool = False,
    ) -> None:
        self.allowed_hosts = tuple(allowed_hosts)
        self.timeout_seconds = timeout_seconds
        self.max_clone_bytes = max_clone_bytes
        self.resolver = resolver
        self.verify_redirects = verify_redirects

    def clone(
        self,
        url: str,
        dest_dir: Path,
        *,
        ref: str | None = None,
        token: str | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> GitCloneResult:
        """Clone ``url`` shallowly into ``dest_dir`` with full security checks."""
        if self.verify_redirects:
            safe_url = check_url_redirects(
                url, allowed_hosts=self.allowed_hosts, resolver=self.resolver
            )
        else:
            safe_url = validate_git_url(
                url, allowed_hosts=self.allowed_hosts, resolver=self.resolver
            )
        return self._run_git_clone(
            safe_url, dest_dir, ref=ref, token=token, cancel_check=cancel_check
        )

    def _run_git_clone(
        self,
        clone_url: str,
        dest_dir: Path,
        *,
        ref: str | None,
        token: str | None,
        cancel_check: Callable[[], bool] | None,
    ) -> GitCloneResult:
        cmd = [
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "core.fsmonitor=false",
            "clone",
            "--depth",
            "1",
            "--no-recurse-submodules",
        ]
        if ref:
            cmd.extend(["--branch", ref])
        cmd.extend([clone_url, str(dest_dir)])

        env = dict(os.environ)
        env["GIT_TERMINAL_PROMPT"] = "0"
        askpass_path: Path | None = None
        try:
            if token:
                # Pass token via single-use askpass script, never in URL or args
                fd, tmp_name = tempfile.mkstemp(
                    suffix=".bat" if os.name == "nt" else ".sh",
                    prefix="ri_askpass_",
                )
                askpass_path = Path(tmp_name)
                os.close(fd)
                if os.name == "nt":
                    askpass_path.write_text("@echo %REPOINTEL_GIT_TOKEN%\n", encoding="utf-8")
                else:
                    askpass_path.write_text(
                        '#!/bin/sh\necho "$REPOINTEL_GIT_TOKEN"\n', encoding="utf-8"
                    )
                    askpass_path.chmod(0o700)
                env["GIT_ASKPASS"] = str(askpass_path)
                env["REPOINTEL_GIT_TOKEN"] = token

            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
            )
            deadline = time.monotonic() + self.timeout_seconds
            while proc.poll() is None:
                if cancel_check is not None and cancel_check():
                    proc.terminate()
                    proc.wait(timeout=5)
                    raise GitSecurityError("Git clone cancelled.")
                if time.monotonic() > deadline:
                    proc.terminate()
                    proc.wait(timeout=5)
                    raise GitSecurityError(f"Git clone timed out after {self.timeout_seconds}s.")
                if WorkspaceStorage.dir_size_bytes(dest_dir) > self.max_clone_bytes:
                    proc.terminate()
                    proc.wait(timeout=5)
                    raise GitSecurityError("Git clone exceeded max_clone_bytes limit.")
                time.sleep(0.05)

            _out, err = proc.communicate()
            if proc.returncode != 0:
                safe_err = err.replace(token, "[REDACTED]") if token else err
                raise GitSecurityError(f"Git clone failed: {safe_err.strip()[:240]}")

            size = WorkspaceStorage.dir_size_bytes(dest_dir)
            if size > self.max_clone_bytes:
                raise GitSecurityError("Git clone exceeded max_clone_bytes limit.")

            sha = subprocess.check_output(
                ["git", "-C", str(dest_dir), "rev-parse", "HEAD"], text=True
            ).strip()
            branch = subprocess.check_output(
                ["git", "-C", str(dest_dir), "rev-parse", "--abbrev-ref", "HEAD"], text=True
            ).strip()
            return GitCloneResult(commit_sha=sha, branch=branch, size_bytes=size)
        finally:
            if askpass_path is not None and askpass_path.exists():
                askpass_path.unlink(missing_ok=True)
