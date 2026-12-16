"""Bounded process-local operational metrics. No URLs, identities, or payloads."""

from collections import OrderedDict, deque
from math import ceil
from threading import Lock

_lock = Lock()
_requests = OrderedDict()
_jobs = deque(maxlen=512)


def record_request(method: str, route: str, status: int, duration_ms: float):
    key = (method, route, status // 100)
    with _lock:
        if key not in _requests:
            if len(_requests) >= 128:
                _requests.popitem(last=False)
            _requests[key] = deque(maxlen=512)
        _requests.move_to_end(key)
        _requests[key].append(duration_ms)


def record_job(outcome: str, queue_ms: float, execution_ms: float):
    with _lock:
        _jobs.append((outcome, max(0, queue_ms), max(0, execution_ms)))


def _summary(values):
    ordered = sorted(values)
    if not ordered:
        return {"samples": 0, "p50_ms": None, "p95_ms": None}
    return {"samples": len(ordered), "p50_ms": round(ordered[ceil(len(ordered) * .5) - 1], 2),
            "p95_ms": round(ordered[ceil(len(ordered) * .95) - 1], 2)}


def snapshot():
    from app.core import database

    with _lock:
        requests = [(key, list(values)) for key, values in _requests.items()]
        jobs = list(_jobs)
    def pool_pressure(engine):
        pool = engine.pool
        pressure = {"pooling": hasattr(pool, "checkedout")}
        if pressure["pooling"]:
            pressure.update(size=pool.size(), checked_out=pool.checkedout(), overflow=pool.overflow())
        return pressure
    return {
        "scope": "process-local, last 512 samples per route",
        "requests": [{"method": k[0], "route": k[1], "status_class": k[2], **_summary(v)}
                     for k, v in requests],
        "jobs": {"queue": _summary([j[1] for j in jobs]), "execution": _summary([j[2] for j in jobs]),
                 "failures": sum(j[0] == "failed" for j in jobs)},
        "database_pool": {"runtime": pool_pressure(database.engine), "admin": pool_pressure(database.admin_engine)},
    }
