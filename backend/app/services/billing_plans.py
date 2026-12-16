"""Founder-review drafts. Amounts are minor currency units, never live prices."""
from dataclasses import dataclass

GiB = 1024 ** 3
MiB = 1024 ** 2


@dataclass(frozen=True)
class Plan:
    name: str
    seats: int
    research: int
    storage: int
    features: tuple[str, ...]
    support: str
    monthly: dict[str, int]

    def price(self, currency: str, interval: str) -> int:
        return self.monthly[currency] * (10 if interval == "annual" else 1)


PLANS = {
    "free": Plan("Free", 1, 5, 100 * MiB, ("marketplace", "trade_intelligence", "csv_export"), "Self-service", {"INR": 0, "USD": 0}),
    "pro_buyer": Plan("Pro Buyer", 3, 50, GiB, ("marketplace", "trade_intelligence", "csv_export", "xlsx_export"), "Standard", {"INR": 699900, "USD": 8200}),
    "pro_supplier": Plan("Pro Supplier", 3, 50, GiB, ("marketplace", "trade_intelligence", "csv_export", "xlsx_export"), "Standard", {"INR": 499900, "USD": 5900}),
    "enterprise": Plan("Enterprise", 10, 500, 10 * GiB, ("marketplace", "trade_intelligence", "csv_export", "xlsx_export"), "By agreement", {"INR": 3500000, "USD": 41200}),
}


def plan_preview():
    return [{"id": key, "name": p.name, "seats": p.seats, "research": p.research, "storage": p.storage,
             "features": p.features, "support": p.support,
             "prices": {currency: {interval: p.price(currency, interval) for interval in ("monthly", "annual")}
                        for currency in p.monthly}} for key, p in PLANS.items()]
