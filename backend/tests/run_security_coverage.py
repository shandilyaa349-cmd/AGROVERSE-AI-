"""Run portable security checks with in-memory databases and stdlib line tracing.

Run from backend with: python tests/run_security_coverage.py
This does not measure PostgreSQL policies, branches, or subprocess coverage.
"""
import os
import socket
import sys
import threading
import trace
from pathlib import Path

os.environ.update({
    "APP_ENV": "test",
    "DATABASE_URL": "sqlite+pysqlite:///:memory:",
    "DATABASE_ADMIN_URL": "sqlite+pysqlite:///:memory:",
    "AGROVERSE_WORKER_RUNTIME": "1",
    "ASK_ALLOW_PAID_PROVIDERS": "false",
    "ASK_PUBLIC_WEB_ENABLED": "false",
    "ASK_EMBEDDING_PROVIDER": "disabled",
    "MONITOR_SCHEDULER_ENABLED": "false",
    "AI_PROVIDER": "deterministic",
})

import pytest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FILES = [
    "app/core/security.py",
    "app/services/workspace_documents.py",
    "app/security/sanitization.py",
    "app/services/ai_providers.py",
    "app/services/ask_embeddings.py",
    "app/services/ask_documents.py",
    "app/trade_ai/ask/orchestrator.py",
    "app/api/ask.py",
    "app/api/v1/enterprise.py",
]
TARGETS = {os.path.normcase(str(ROOT / path)): path for path in FILES}
HITS = {path: set() for path in FILES}


def local_trace(frame, event, arg):
    if event == "line":
        path = TARGETS.get(os.path.normcase(frame.f_code.co_filename))
        if path:
            HITS[path].add(frame.f_lineno)
    return local_trace


def global_trace(frame, event, arg):
    if os.path.normcase(frame.f_code.co_filename) in TARGETS:
        return local_trace
    return None


_socketpair = socket.socketpair
_connect = socket.socket.connect
_state = threading.local()


def local_socketpair(*args, **kwargs):
    # Windows may implement socketpair with a temporary loopback connection.
    _state.socketpair = True
    try:
        return _socketpair(*args, **kwargs)
    finally:
        _state.socketpair = False


def deny_connect(sock, address):
    if getattr(_state, "socketpair", False) and address[0] == "127.0.0.1":
        return _connect(sock, address)
    raise AssertionError("Network connections are forbidden during security checks")


if __name__ == "__main__":
    socket.socket.connect = deny_connect
    socket.socketpair = local_socketpair
    sys.settrace(global_trace)
    threading.settrace(global_trace)
    try:
        result = pytest.main([
            "-q", "-p", "no:cacheprovider",
            "tests/test_backend_security_synthetic.py",
            "tests/test_ask_documents.py",
            "tests/test_ask_embeddings.py",
            "tests/test_streaming_limits.py",
        ])
    finally:
        sys.settrace(None)
        threading.settrace(None)
    print("\nLine coverage (stdlib trace, targeted run only)")
    for path in FILES:
        executable = set(trace._find_executable_linenos(str(ROOT / path)))
        hit = executable & HITS[path]
        print(f"{path}: {len(hit)}/{len(executable)} ({100 * len(hit) / max(1, len(executable)):.1f}%)")
    sys.exit(result)
