"""HTTPX transport that connects only to an SSRF-validated DNS address."""

from __future__ import annotations

from collections.abc import Iterable

import httpcore
import httpx

from app.security.ask_guards import ValidatedTarget


def _normalize_host(host: str | bytes) -> str:
    if isinstance(host, bytes):
        host = host.decode("ascii")
    return host.encode("idna").decode("ascii").lower().rstrip(".")


class PinnedNetworkBackend(httpcore.SyncBackend):
    """Substitute the socket destination without changing the HTTP/TLS origin host."""

    def __init__(self, target: ValidatedTarget, backend: httpcore.SyncBackend | None = None) -> None:
        self._target_host = _normalize_host(target.host)
        self._target_port = target.port
        self._addresses = target.resolved_ips
        self._backend = backend or httpcore.SyncBackend()

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.NetworkStream:
        if _normalize_host(host) != self._target_host or port != self._target_port:
            raise httpcore.ConnectError("Connection origin does not match the validated SSRF target.")
        if not self._addresses:
            raise httpcore.ConnectError("Validated SSRF target has no pinned addresses.")

        last_error: httpcore.ConnectError | None = None
        for address in self._addresses:
            try:
                return self._backend.connect_tcp(
                    address,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except httpcore.ConnectError as exc:
                last_error = exc

        assert last_error is not None
        raise last_error


class PinnedHTTPTransport(httpx.HTTPTransport):
    """An HTTPX transport whose TCP destination is pinned to a validated DNS answer."""

    def __init__(self, target: ValidatedTarget) -> None:
        super().__init__(trust_env=False)
        limits = httpx.Limits()
        self._pool = httpcore.ConnectionPool(
            ssl_context=httpcore.default_ssl_context(),
            max_connections=limits.max_connections,
            max_keepalive_connections=limits.max_keepalive_connections,
            keepalive_expiry=limits.keepalive_expiry,
            network_backend=PinnedNetworkBackend(target),
        )
