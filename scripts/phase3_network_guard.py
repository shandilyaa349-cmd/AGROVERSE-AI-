"""Pytest-only guard for the disposable Phase 3 environment."""
import ipaddress
import sys


def _loopback(host):
    if host in (None, "localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except (ValueError, TypeError):
        return False


def _audit(event, args):
    if event == "socket.connect" and isinstance(args[1], tuple):
        host, port = args[1][:2]
        if not _loopback(host) or port in (5439, 11434):
            raise OSError("External or application service access disabled in Phase 3 tests")
    if event == "socket.getaddrinfo" and not _loopback(args[0]):
        raise OSError("External DNS disabled in Phase 3 tests")
    if event == "socket.sendto" and isinstance(args[1], tuple) and not _loopback(args[1][0]):
        raise OSError("External datagrams disabled in Phase 3 tests")


sys.addaudithook(_audit)
