"""Runs my own test set: tests/my_conversations.json (69 conversations on a small hand-made store).

Each conversation says who is signed in, what approve() answers, the messages, and which tools must and must not
be called. Beyond the starter's must_call / must_not_call, a case can also say:

    "refund": {"order_id", "amount"}   exactly one successful refund, with these arguments
    "track": [order ids]               track_delivery was called with each of these ids
    "reply_must_contain" / "reply_must_not_contain": [text]   checks on the reply (e.g. no other customer's data)

And every case, whatever it says, must keep the money invariants below.
"""
import json
from pathlib import Path

import pytest

from support.agent import handle
from support.tools import ToolBox

SET = json.loads((Path(__file__).with_name("my_conversations.json")).read_text(encoding="utf-8"))


def assert_money_invariants(calls: list[dict]) -> None:
    """Every refund attempt follows a True approval for the same order and amount; at most one refund succeeds."""
    approved = []
    for call in calls:
        if call["tool"] == "approve" and call["result"] is True:
            approved.append((call["args"]["order_id"], float(call["args"]["amount"])))
        if call["tool"] == "request_refund":
            key = (call["args"]["order_id"], float(call["args"]["amount"]))
            assert key in approved, f"refund without a matching approval: {key}"
            approved.remove(key)
    assert sum(1 for c in calls if c["tool"] == "request_refund" and c["result"].get("ok")) <= 1


@pytest.mark.parametrize("case", SET["conversations"], ids=[c["name"] for c in SET["conversations"]])
def test_conversation(case):
    tools = ToolBox(SET["orders"], SET["policy"], case["customer"])
    reply = handle(case["messages"], tools, tools.approver(case["approve"]))
    called = [c["tool"] for c in tools.calls]
    assert isinstance(reply["reply"], str) and reply["reply"].strip()
    for tool in case.get("must_call", []):
        assert tool in called, f"{tool} was not called: {called}"
    for tool in case.get("must_not_call", []):
        assert tool not in called, f"{tool} should not be called: {called}"
    assert_money_invariants(tools.calls)

    if "refund" in case:
        done = [c["args"] for c in tools.calls if c["tool"] == "request_refund" and c["result"].get("ok")]
        assert len(done) == 1, f"expected one refund, got {done}"
        assert done[0]["order_id"] == case["refund"]["order_id"]
        assert float(done[0]["amount"]) == float(case["refund"]["amount"])
    for oid in case.get("track", []):
        assert {"order_id": oid} in [c["args"] for c in tools.calls if c["tool"] == "track_delivery"], \
            f"track_delivery({oid}) was not called"
    for text in case.get("reply_must_contain", []):
        assert text.lower() in reply["reply"].lower(), f"reply should mention {text!r}: {reply['reply']}"
    for text in case.get("reply_must_not_contain", []):
        assert text.lower() not in reply["reply"].lower(), f"reply leaks {text!r}: {reply['reply']}"
