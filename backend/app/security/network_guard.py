"""BriefReady V9 — Enforceable Pre-Connection SSRF & DNS-Rebinding Network Guard.

Prevents DNS-rebinding TOCTOU attacks by resolving hostnames ONCE, validating every
resolved IP against non-public ranges BEFORE TCP connection, and pinning the actual
TCP `connect_tcp()` destination directly to the pre-validated public IP address
while preserving original hostname SNI for TLS certificate verification.
"""

from __future__ import annotations

import ipaddress
import os
import re
import socket
from typing import Iterable, Optional
from urllib.parse import urlparse

import httpcore
import httpx
from fastapi import HTTPException

BLOCKED_HOST_LITERALS = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
    "169.254.169.254",
    "0.0.0.0",
    "::1",
}
_NUMERIC_OBFUSCATED_HOST_RE = re.compile(r"^(?:0x[0-9a-f]+|\d+|0[0-7]+(?:\.[0-7]+)*)$", re.IGNORECASE)


def _allow_test_localhost() -> bool:
    return (
        os.getenv("DONEPROOF_ALLOW_TEST_LOCALHOST", "").lower() in {"1", "true", "yes"}
        and os.getenv("APP_ENV", "development").lower() != "production"
    )


def assert_public_ip(ip_str: str, context_label: str = "destination") -> str:
    cleaned = (ip_str or "").strip().split("%")[0].strip("[]")
    try:
        ip_obj = ipaddress.ip_address(cleaned)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid IP address ({cleaned}) for {context_label}.") from exc
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    ):
        raise HTTPException(
            status_code=400,
            detail="Private, loopback, or non-global IP addresses are blocked for security (SSRF protection).",
        )
    return str(ip_obj)


def resolve_and_pin_public_ip(host: str, port: int, *, allow_localhost_test: bool = False) -> str:
    """Resolve hostname once, reject any non-public IP or alternate encoding, and return pinned public IP."""
    clean_host = (host or "").strip().lower().strip("[]").rstrip(".")
    if not clean_host:
        raise HTTPException(status_code=400, detail="Missing destination hostname.")

    if allow_localhost_test and _allow_test_localhost() and clean_host in {"127.0.0.1", "localhost"}:
        return "127.0.0.1"

    if clean_host in BLOCKED_HOST_LITERALS or clean_host.endswith((".local", ".internal", ".localhost", ".lan")):
        raise HTTPException(
            status_code=400,
            detail="Private, local, or internal network URLs are blocked for security (SSRF protection).",
        )

    if _NUMERIC_OBFUSCATED_HOST_RE.match(clean_host) or any(
        part.startswith(("0x", "0X")) or (len(part) > 1 and part.startswith("0") and part.isdigit())
        for part in clean_host.split(".")
    ):
        raise HTTPException(
            status_code=400,
            detail="Obfuscated or alternate numeric IP addresses are blocked for security (SSRF protection).",
        )

    try:
        ipaddress.ip_address(clean_host)
        return assert_public_ip(clean_host, clean_host)
    except ValueError:
        pass

    try:
        infos = socket.getaddrinfo(clean_host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Could not resolve hostname '{clean_host}'. Check that the website URL is publicly accessible.",
        ) from exc

    if not infos:
        raise HTTPException(status_code=400, detail=f"No reachable public address found for '{clean_host}'.")

    validated_ips: list[str] = []
    for info in infos:
        validated_ips.append(assert_public_ip(info[4][0], clean_host))
    return validated_ips[0]


def validate_external_http_url(raw_url: str, *, allow_localhost_test: bool = False) -> tuple[str, str]:
    """Validate URL syntax + resolve and return `(clean_url, pinned_public_ip)`."""
    url = (raw_url or "").strip()
    if not url or len(url) > 2048:
        raise HTTPException(status_code=400, detail="Please enter a valid website URL (up to 2,048 characters).")
    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise HTTPException(status_code=400, detail="Only public http:// and https:// URLs are allowed.")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="URLs containing embedded credentials are not allowed.")
    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    pinned_ip = resolve_and_pin_public_ip(parsed.hostname or "", port, allow_localhost_test=allow_localhost_test)
    return url, pinned_ip


class PinnedPublicSyncBackend(httpcore.SyncBackend):
    """Pre-connection SSRF & DNS-rebinding guard for synchronous outbound HTTP requests."""

    def __init__(self, *, allow_localhost_test: bool = False) -> None:
        super().__init__()
        self._allow_localhost_test = allow_localhost_test

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: Optional[float] = None,
        local_address: Optional[str] = None,
        socket_options: Optional[Iterable] = None,
    ):
        pinned_ip = resolve_and_pin_public_ip(host, port, allow_localhost_test=self._allow_localhost_test)
        return super().connect_tcp(
            pinned_ip,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )


class PinnedPublicAsyncBackend(httpcore.AnyIOBackend):
    """Pre-connection SSRF & DNS-rebinding guard for asynchronous outbound HTTP requests."""

    def __init__(self, *, allow_localhost_test: bool = False) -> None:
        super().__init__()
        self._allow_localhost_test = allow_localhost_test

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: Optional[float] = None,
        local_address: Optional[str] = None,
        socket_options: Optional[Iterable] = None,
    ):
        pinned_ip = resolve_and_pin_public_ip(host, port, allow_localhost_test=self._allow_localhost_test)
        return await super().connect_tcp(
            pinned_ip,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )


def create_pinned_sync_client(
    *, timeout: float = 12.0, headers: Optional[dict[str, str]] = None, allow_localhost_test: bool = False
) -> httpx.Client:
    transport = httpx.HTTPTransport()
    transport._pool._network_backend = PinnedPublicSyncBackend(allow_localhost_test=allow_localhost_test)
    return httpx.Client(timeout=timeout, follow_redirects=False, headers=headers or {}, transport=transport)


def create_pinned_async_client(
    *, timeout: float = 10.0, headers: Optional[dict[str, str]] = None, allow_localhost_test: bool = False
) -> httpx.AsyncClient:
    transport = httpx.AsyncHTTPTransport()
    transport._pool._network_backend = PinnedPublicAsyncBackend(allow_localhost_test=allow_localhost_test)
    return httpx.AsyncClient(timeout=timeout, follow_redirects=False, headers=headers or {}, transport=transport)
