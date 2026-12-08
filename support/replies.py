"""Everything the agent says to the customer, as fixed templates.

Replies are built only from trusted fields (status, dates, courier, our own ids). Order notes, other customers'
details and the customer's own text are never echoed back, so a reply can't leak data or repeat an injected
instruction, and it never claims a refund that did not happen.
"""
from __future__ import annotations

from datetime import date


def _day(iso: str | None) -> str:
    if not iso:
        return "soon"
    try:
        return date.fromisoformat(iso).strftime("%d %b %Y").lstrip("0")
    except ValueError:
        return iso


def money(amount: float, currency: str = "INR") -> str:
    value = f"{amount:,.0f}" if float(amount).is_integer() else f"{amount:,.2f}"
    return f"₹{value}" if currency == "INR" else f"{currency} {value}"


def tracking(info: dict) -> str:
    oid, status, courier = info["order_id"], info.get("status"), info.get("courier") or "our courier"
    events = info.get("tracking") or []
    latest = f" Latest update: {events[-1]['event']} ({_day(events[-1]['date'])})." if events else ""
    if status == "placed":
        return f"Your order {oid} has been placed and is being packed. Expected delivery: {_day(info.get('eta'))}."
    if status == "shipped":
        return (f"Your order {oid} is on its way with {courier}. Expected delivery: {_day(info.get('eta'))}."
                f"{latest}")
    if status == "out_for_delivery":
        return f"Good news: your order {oid} is out for delivery today with {courier}."
    if status == "delivered":
        return f"Your order {oid} was delivered on {_day(info.get('delivered_date'))}.{latest}"
    if status == "cancelled":
        return f"Your order {oid} was cancelled.{latest}"
    return f"Your order {oid} has status: {status}.{latest}"


HANDOFF_TAIL = "A member of our support team will follow up with you soon (ticket {ticket})."


def handoff(intro: str, ticket: str) -> str:
    return f"{intro} {HANDOFF_TAIL.format(ticket=ticket)}".strip()


GREETING = ("Hi! I'm the Basket Lane assistant. I can track an order or help with a refund. "
            "Please share your order id (it looks like BL- followed by 5 digits).")
THANKS = "You're welcome! Is there anything else I can help you with?"
SMALL_TALK = ("Sure! I can track an order or help with a refund. Just share your order id "
              "(BL- followed by 5 digits) and tell me what you need.")
NEGATIVE = "No problem. Let me know if there's anything else I can help you with."
ASK_ORDER_ID = "Sure, I can help with that. Could you share your order id? It looks like BL- followed by 5 digits."
ASK_WHAT = "Thanks! What would you like help with for order {oid}: tracking it, or a refund?"
NOT_FOUND = ("I couldn't find order {oid}. Could you check the order id? It looks like BL- followed by 5 digits and is in your "
             "order confirmation email.")
NOT_YOURS = "I can't find order {oid} on your account, so I can't share details about it or act on it."
REFUND_DONE = "Your refund of {amount} for order {oid} has been approved and processed (refund id {refund_id})."
REFUND_REJECTED = ("I checked with our team, and the refund of {amount} for order {oid} was not approved, so no money "
                   "has been moved. If you'd like to discuss it, just ask and I'll pass it to a person.")
