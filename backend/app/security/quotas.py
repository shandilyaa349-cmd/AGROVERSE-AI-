"""Per-tenant quotas, hard spending/usage caps, and owner alert simulation."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Callable

logger = logging.getLogger("agroverse.security.quotas")

QUOTA_METRICS = frozenset(
    {
        "api_requests",
        "ai_tokens",
        "ai_jobs",
        "storage_bytes",
        "uploads",
        "emails",
    }
)


@dataclass(frozen=True, slots=True)
class QuotaPolicy:
    """Hard caps and soft warning ratio for a tenant organization."""

    daily_api_requests: int = 5000
    daily_ai_tokens: int = 100_000
    daily_ai_jobs: int = 50
    storage_bytes: int = 100 * 1024 * 1024
    daily_uploads: int = 100
    daily_emails: int = 50
    alert_threshold_ratio: float = 0.80

    def cap_for(self, metric: str) -> int:
        """Return configured integer cap for a supported quota metric."""
        mapping = {
            "api_requests": self.daily_api_requests,
            "ai_tokens": self.daily_ai_tokens,
            "ai_jobs": self.daily_ai_jobs,
            "storage_bytes": self.storage_bytes,
            "uploads": self.daily_uploads,
            "emails": self.daily_emails,
        }
        if metric not in mapping:
            raise ValueError(f"Unsupported quota metric: {metric}")
        return mapping[metric]


@dataclass(slots=True)
class QuotaUsage:
    """Mutable per-tenant consumption counters with daily rollover tracking."""

    usage_date: date
    api_requests: int = 0
    ai_tokens: int = 0
    ai_jobs: int = 0
    storage_bytes: int = 0
    uploads: int = 0
    emails: int = 0

    def get(self, metric: str) -> int:
        """Read current counter for metric."""
        if metric not in QUOTA_METRICS:
            raise ValueError(f"Unsupported quota metric: {metric}")
        return int(getattr(self, metric))

    def set(self, metric: str, value: int) -> None:
        """Update counter for metric."""
        if metric not in QUOTA_METRICS:
            raise ValueError(f"Unsupported quota metric: {metric}")
        setattr(self, metric, max(0, value))

    def to_dict(self) -> dict[str, int | str]:
        """Serialize usage snapshot as a plain dictionary."""
        return {
            "usage_date": self.usage_date.isoformat(),
            "api_requests": self.api_requests,
            "ai_tokens": self.ai_tokens,
            "ai_jobs": self.ai_jobs,
            "storage_bytes": self.storage_bytes,
            "uploads": self.uploads,
            "emails": self.emails,
        }


@dataclass(frozen=True, slots=True)
class OwnerAlertEvent:
    """Simulated alert emitted to platform/tenant owners on threshold or hard cap events."""

    tenant_id: str
    metric: str
    severity: str  # "warning" | "critical_cap_reached"
    used: int
    cap: int
    ratio: float
    created_at: datetime
    message: str


class QuotaExceededError(Exception):
    """Raised when consuming a metric would exceed the tenant's hard cap."""

    def __init__(self, tenant_id: str, metric: str, used: int, requested: int, cap: int) -> None:
        self.tenant_id = tenant_id
        self.metric = metric
        self.used = used
        self.requested = requested
        self.cap = cap
        super().__init__(
            f"Quota exceeded for tenant '{tenant_id}' on '{metric}': "
            f"used={used}, requested={requested}, cap={cap}."
        )


def _utc_today() -> date:
    return datetime.now(timezone.utc).date()


class TenantQuotaManager:
    """Thread-safe per-tenant quota enforcer with hard caps and deduplicated owner alerts."""

    def __init__(
        self,
        default_policy: QuotaPolicy | None = None,
        *,
        date_provider: Callable[[], date] = _utc_today,
        alert_sink: Callable[[OwnerAlertEvent], None] | None = None,
    ) -> None:
        self.default_policy = default_policy or QuotaPolicy()
        self._date_provider = date_provider
        self._alert_sink = alert_sink
        self._policies: dict[str, QuotaPolicy] = {}
        self._usage: dict[str, QuotaUsage] = {}
        self._emitted_alerts: set[tuple[str, str, str, str]] = set()
        self._alert_history: list[OwnerAlertEvent] = []
        self._lock = threading.Lock()

    def set_tenant_policy(self, tenant_id: str, policy: QuotaPolicy) -> None:
        """Assign a custom QuotaPolicy to a specific tenant."""
        with self._lock:
            self._policies[tenant_id] = policy

    def get_tenant_policy(self, tenant_id: str) -> QuotaPolicy:
        """Return the active QuotaPolicy for a tenant."""
        with self._lock:
            return self._policies.get(tenant_id, self.default_policy)

    def _get_or_rollover_usage(self, tenant_id: str) -> QuotaUsage:
        today = self._date_provider()
        usage = self._usage.get(tenant_id)
        if usage is None:
            usage = QuotaUsage(usage_date=today)
            self._usage[tenant_id] = usage
            return usage
        if usage.usage_date != today:
            # Storage persists across days; daily counters reset on rollover.
            persisted_storage = usage.storage_bytes
            usage = QuotaUsage(usage_date=today, storage_bytes=persisted_storage)
            self._usage[tenant_id] = usage
        return usage

    def _emit_alert_locked(
        self,
        *,
        tenant_id: str,
        metric: str,
        severity: str,
        used: int,
        cap: int,
        usage_date: date,
    ) -> OwnerAlertEvent | None:
        dedup_key = (tenant_id, usage_date.isoformat(), metric, severity)
        if dedup_key in self._emitted_alerts:
            return None
        self._emitted_alerts.add(dedup_key)
        ratio = (used / cap) if cap > 0 else 1.0
        event = OwnerAlertEvent(
            tenant_id=tenant_id,
            metric=metric,
            severity=severity,
            used=used,
            cap=cap,
            ratio=round(ratio, 4),
            created_at=datetime.now(timezone.utc),
            message=(
                f"[{severity}] Tenant {tenant_id} reached {used}/{cap} "
                f"({ratio:.0%}) for {metric}."
            ),
        )
        self._alert_history.append(event)
        logger.warning(
            "Tenant quota alert triggered",
            extra={
                "extra_fields": {
                    "tenant_id": tenant_id,
                    "metric": metric,
                    "severity": severity,
                    "used": used,
                    "cap": cap,
                }
            },
        )
        if self._alert_sink is not None:
            self._alert_sink(event)
        return event

    def consume(self, tenant_id: str, metric: str, amount: int = 1) -> QuotaUsage:
        """Atomically check hard cap, increment usage, and emit soft/hard owner alerts."""
        if amount < 0:
            raise ValueError("amount must be non-negative")
        if metric not in QUOTA_METRICS:
            raise ValueError(f"Unsupported quota metric: {metric}")

        with self._lock:
            policy = self._policies.get(tenant_id, self.default_policy)
            usage = self._get_or_rollover_usage(tenant_id)
            cap = policy.cap_for(metric)
            current = usage.get(metric)
            projected = current + amount

            if projected > cap:
                self._emit_alert_locked(
                    tenant_id=tenant_id,
                    metric=metric,
                    severity="critical_cap_reached",
                    used=current,
                    cap=cap,
                    usage_date=usage.usage_date,
                )
                raise QuotaExceededError(tenant_id, metric, current, amount, cap)

            usage.set(metric, projected)
            if cap > 0 and projected >= cap * policy.alert_threshold_ratio:
                self._emit_alert_locked(
                    tenant_id=tenant_id,
                    metric=metric,
                    severity="warning",
                    used=projected,
                    cap=cap,
                    usage_date=usage.usage_date,
                )
            return QuotaUsage(
                usage_date=usage.usage_date,
                api_requests=usage.api_requests,
                ai_tokens=usage.ai_tokens,
                ai_jobs=usage.ai_jobs,
                storage_bytes=usage.storage_bytes,
                uploads=usage.uploads,
                emails=usage.emails,
            )

    def release_storage(self, tenant_id: str, bytes_freed: int) -> int:
        """Decrement tenant storage bytes when files are deleted."""
        if bytes_freed < 0:
            raise ValueError("bytes_freed must be non-negative")
        with self._lock:
            usage = self._get_or_rollover_usage(tenant_id)
            usage.storage_bytes = max(0, usage.storage_bytes - bytes_freed)
            return usage.storage_bytes

    def get_usage_snapshot(self, tenant_id: str) -> dict[str, object]:
        """Return usage counters alongside configured policy caps."""
        with self._lock:
            policy = self._policies.get(tenant_id, self.default_policy)
            usage = self._get_or_rollover_usage(tenant_id)
            return {
                "tenant_id": tenant_id,
                "usage": usage.to_dict(),
                "caps": {
                    "api_requests": policy.daily_api_requests,
                    "ai_tokens": policy.daily_ai_tokens,
                    "ai_jobs": policy.daily_ai_jobs,
                    "storage_bytes": policy.storage_bytes,
                    "uploads": policy.daily_uploads,
                    "emails": policy.daily_emails,
                },
                "alert_threshold_ratio": policy.alert_threshold_ratio,
            }

    def list_alerts(self, tenant_id: str | None = None) -> list[OwnerAlertEvent]:
        """Return recorded owner alert events, optionally filtered by tenant_id."""
        with self._lock:
            if tenant_id is None:
                return list(self._alert_history)
            return [evt for evt in self._alert_history if evt.tenant_id == tenant_id]

    def reset_tenant_usage(self, tenant_id: str) -> None:
        """Reset usage counters and deduplicated alert markers for a tenant (admin/test recovery)."""
        with self._lock:
            self._usage.pop(tenant_id, None)
            self._emitted_alerts = {
                key for key in self._emitted_alerts if key[0] != tenant_id
            }
