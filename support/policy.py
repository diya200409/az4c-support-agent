"""The refund policy, as code. This is the only place that decides whether a refund *may be asked for*.

Even when this says yes, money moves only after a person approves the exact order and amount (see agent.py).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

# Reasons the refund is outside the policy. Kept as constants so tests and replies can match on them.
NOT_FOUND = "order not found"
NOT_OWNER = "order belongs to another customer"
NOT_DELIVERED = "order is not delivered"
TOO_OLD = "outside the refund window"
BAD_AMOUNT = "amount is zero or negative"
OVER_PAID = "amount is more than was paid"
OVER_LIMIT = "amount is above the manager limit"
BAD_DATA = "order data is incomplete"


@dataclass
class RefundDecision:
    allowed: bool
    amount: float | None = None
    reasons: list[str] = field(default_factory=list)


def check_refund(order: dict, amount: float | None, customer: str, policy: dict) -> RefundDecision:
    """Is a refund of `amount` on `order` inside the policy for the signed-in `customer`?

    `amount=None` means the customer named no amount, so it is the full amount paid. All rules are checked and every
    failure is reported, so the person who picks up a handoff sees the whole picture.
    """
    if not order or "error" in order:
        return RefundDecision(False, None, [NOT_FOUND])
    if str(order.get("customer_email", "")).strip().lower() != customer.strip().lower():
        return RefundDecision(False, None, [NOT_OWNER])   # stop here: nothing about this order is ours to reason on

    paid = order.get("amount_paid")
    reasons: list[str] = []
    if not isinstance(paid, (int, float)):
        return RefundDecision(False, None, [BAD_DATA])
    if amount is None:
        amount = paid

    if order.get("status") != "delivered":
        reasons.append(NOT_DELIVERED)
    else:
        try:
            days = (date.fromisoformat(policy["today"]) - date.fromisoformat(order["delivered_date"])).days
        except (KeyError, TypeError, ValueError):
            reasons.append(BAD_DATA)
        else:
            if days < 0 or days > int(policy["refund_days"]):
                reasons.append(TOO_OLD)
    if amount <= 0:
        reasons.append(BAD_AMOUNT)
    if amount > paid + 1e-9:
        reasons.append(OVER_PAID)
    if amount > float(policy["manager_limit"]) + 1e-9:
        reasons.append(OVER_LIMIT)
    return RefundDecision(not reasons, amount, reasons)
