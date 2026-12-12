"""SSRF & DNS-rebinding defense: pre-connection hostname validation and pinned public network backends."""

from __future__ import annotations

import ipaddress
import socket
import typing
from urllib.parse import urlparse

import httpcore
import httpx
from fastapi import HTTPException
from httpcore._backends.anyio import AnyIOBackend
from httpcore._backends.sync import SyncBackend

BLOCKED_URL_HOSTS = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
    "169.254.169.254",
    "fd00:ec2::254",
    "0.0.0.0",
    "::1",
    "::",
}

_NON_STANDARD_INT_HOST = (
    # Single decimal integer (2130706433), hex (0x7f000001), or dotted octal/hex segments (0177.0.0.1)
    r"^(?:0x[0-9a-f]+|\d+)$"
)
import re  # noqa: E402

_SINGLE_NUM_RE = re.compile(_NON_STANDARD_INT_HOST, re.IGNORECASE)
_OCTAL_OR_HEX_OCTET_RE = re.compile(r"^(?:0[0-7]+|0x[0-9a-f]+)$", re.IGNORECASE)


def is_public_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True strictly for globally routable public IPs (blocks CGNAT, loopback, link-local, RFC1918, mapped IPv4)."""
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
        return False
    if isinstance(ip_obj, ipaddress.IPv4Address):
        # Carrier-Grade NAT (100.64.0.0/10) and benchmarking networks (198.18.0.0/15)
        if ip_obj in ipaddress.ip_network("100.64.0.0/10") or ip_obj in ipaddress.ip_network("198.18.0.0/15"):
            return False
    return True


def _reject_obfuscated_ip_host(host: str) -> None:
    if _SINGLE_NUM_RE.match(host):
        raise HTTPException(
            status_code=400,
            detail="Numeric or obfuscated IP hostnames are blocked for security (SSRF protection).",
        )
    parts = host.split(".")
    if len(parts) == 4 and any(_OCTAL_OR_HEX_OCTET_RE.match(p) for p in parts):
        raise HTTPException(
            status_code=400,
            detail="Octal or hex IPv4 notation is blocked for security (SSRF protection).",
        )


def resolve_public_hostname(host: str, port: int) -> list[str]:
    """Validate hostname string and resolve DNS records, returning verified public IP strings only."""
    cleaned = (host or "").strip().strip("[]").lower().rstrip(".")
    if not cleaned or cleaned in BLOCKED_URL_HOSTS or cleaned.endswith(
        (".local", ".internal", ".localhost", ".lan", ".home", ".corp", ".arpa")
    ):
        raise HTTPException(
            status_code=400,
            detail="Private, local, or internal network URLs are blocked for security (SSRF protection).",
        )

    _reject_obfuscated_ip_host(cleaned)

    try:
        ip_literal = ipaddress.ip_address(cleaned)
        if not is_public_ip(ip_literal):
            raise HTTPException(
                status_code=400,
                detail="Private, loopback, or non-global IP addresses are blocked for security (SSRF protection).",
            )
        return [str(ip_literal)]
    except ValueError:
        pass

    try:
        infos = socket.getaddrinfo(cleaned, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise HTTPException(
            status_code=400,
            detail=f"Could not resolve hostname '{cleaned}'. Check that the website URL is publicly accessible.",
        )

    if not infos:
        raise HTTPException(status_code=400, detail=f"No reachable public address found for '{cleaned}'.")

    verified_ips: list[str] = []
    for info in infos:
        ip_str = str(info[4][0]).split("%", 1)[0]
        try:
            resolved_ip = ipaddress.ip_address(ip_str)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid IP resolution for URL.")
        if not is_public_ip(resolved_ip):
            raise HTTPException(
                status_code=400,
                detail="This URL resolves to a private or internal network address and is blocked (SSRF protection).",
            )
        norm = str(resolved_ip)
        if norm not in verified_ips:
            verified_ips.append(norm)
    return verified_ips


def validate_safe_external_url(raw_url: str) -> str:
    """Strictly validate an external http(s) URL against SSRF & DNS obfuscation."""
    url = (raw_url or "").strip()
    if not url or len(url) > 2048:
        raise HTTPException(status_code=400, detail="Please enter a valid website URL (up to 2,048 characters).")
    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise HTTPException(status_code=400, detail="Only public http:// and https:// URLs are allowed.")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="URLs containing embedded credentials are not allowed.")
    host = (parsed.hostname or "").strip()
    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    resolve_public_hostname(host, port)
    return url


class PinnedPublicAsyncBackend(AnyIOBackend):
    """Async network backend that resolves + validates public IPs and dials the pinned public IP directly."""

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: typing.Iterable[httpcore._backends.base.SOCKET_OPTION] | None = None,  # type: ignore[name-defined]
    ) -> httpcore.AsyncNetworkStream:
        verified_ips = resolve_public_hostname(host, port)
        last_exc: Exception | None = None
        for pinned_ip in verified_ips:
            try:
                return await super().connect_tcp(
                    pinned_ip,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except Exception as exc:
                last_exc = exc
        if last_exc is not None:
            raise last_exc
        raise HTTPException(status_code=400, detail="Could not establish connection to public IP address.")


class PinnedPublicSyncBackend(SyncBackend):
    """Sync network backend that resolves + validates public IPs and dials the pinned public IP directly."""

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: typing.Iterable[httpcore._backends.base.SOCKET_OPTION] | None = None,  # type: ignore[name-defined]
    ) -> httpcore.NetworkStream:
        verified_ips = resolve_public_hostname(host, port)
        last_exc: Exception | None = None
        for pinned_ip in verified_ips:
            try:
                return super().connect_tcp(
                    pinned_ip,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except Exception as exc:
                last_exc = exc
        if last_exc is not None:
            raise last_exc
        raise HTTPException(status_code=400, detail="Could not establish connection to public IP address.")


def build_ssrf_safe_async_client(
    *,
    timeout: float = 10.0,
    headers: dict[str, str] | None = None,
) -> httpx.AsyncClient:
    """Create an httpx.AsyncClient whose transport dials ONLY pre-validated pinned public IPs."""
    transport = httpx.AsyncHTTPTransport(retries=0)
    if hasattr(transport, "_pool") and hasattr(transport._pool, "_network_backend"):
        transport._pool._network_backend = PinnedPublicAsyncBackend()
    return httpx.AsyncClient(
        transport=transport,
        timeout=timeout,
        follow_redirects=False,
        headers=headers or {"User-Agent": "BriefReady-SafeFetcher/6.0"},
        trust_env=False,
    )
