"""Gather evidence, retrieve the published process and evaluate recorded milestones."""

from collections import Counter
from decimal import Decimal
import hashlib
import json
import re
import httpx

from backend.agents import retrieval
from . import archive, source

PROCESS = "https://www.tf-pm.org/competitions-awards/bpi-challenge/2019"
# Attributed paraphrases of the process owner's four flows, in publication order.
FLOWS = [
    {
        "title": "3-way match, invoice after GR",
        "text": "Goods receipt based verification applies. Compare the order, goods receipt and invoice values. The invoice follows receipt.",
    },
    {
        "title": "3-way match, invoice before GR",
        "text": "An invoice may arrive before goods receipt. Clearance requires receipt and matching values. A user or batch process can remove the block.",
    },
    {
        "title": "2-way match",
        "text": "Compare invoice amounts to the order value. Partial invoices may consume the order in stages. No separate goods receipt is required.",
    },
    {
        "title": "Consignment",
        "text": "Invoices are handled separately for consignment. The absence of an invoice against the order item is expected.",
    },
]
INDEX = retrieval.index(FLOWS)
VERSION = hashlib.sha256(
    json.dumps([archive.SHA, PROCESS, FLOWS, "rules-1"]).encode()
).hexdigest()
MODEL = "qwen2.5:0.5b"
QUESTION = re.compile(
    r"\b(invoice|status|recei\w*|holding|held|block\w*|clear\w*|pending|cancel\w*|waiting|goods|happen\w*|review|match\w*|timeline|changed|delay\w*)\b",
    re.I,
)


def plan(question, key):
    text = question.lower()
    if re.search(
        r"\b(delete|drop|update|insert|alter|select|approve|execute|pay|transfer)\b",
        text,
    ):
        raise ValueError(
            "Only status questions are accepted. Use the review controls for actions."
        )
    if not QUESTION.search(text) or re.search(
        r"\b(bank|contact|address|phone|email|tax|forecast|predict|tomorrow|yesterday|as of)\b",
        text,
    ):
        raise ValueError(
            "Ask about the selected item's invoice, goods receipt or clearance at the displayed event."
        )
    numbers = re.findall(r"\d+", text)
    order, item = key.split("_")
    if numbers and numbers not in (
        [order],
        [order, item],
        [order, str(int(item))],
        [item],
    ):
        raise ValueError(
            "Select the matching order and item first. Only one item can be reviewed at a time."
        )
    return "invoice_status"


def retrieve(item):
    ranking = retrieval.rank(item["category"], INDEX)
    expected = next(
        i for i, flow in enumerate(FLOWS) if flow["title"] == item["category"]
    )
    if (
        expected not in ranking
        or (item["gr_required"], item["gr_based"])
        != [(1, 1), (1, 0), (0, 0), (1, 0)][expected]
    ):
        raise ValueError(
            "The matching category and verification flags need manual review."
        )
    return dict(
        FLOWS[expected],
        section=expected + 1,
        url=PROCESS,
        rank=ranking.index(expected) + 1,
    )


def evaluate(item):
    events = item["events"]
    names = [e["activity"] for e in events]
    counts = Counter(names)
    invoice = "Record Invoice Receipt"
    goods = "Record Goods Receipt"
    order = "Create Purchase Order Item"
    cleared = "Clear Invoice"
    cancel = "Cancel Invoice Receipt"
    if (
        cancel in names
        and cleared in names
        and names.index(cleared) < len(names) - 1 - names[::-1].index(cancel)
    ):
        return (
            "review",
            "Cancellation after clearance",
            "An invoice receipt was cancelled after a clearance on this item. The log gives no reason or confirmation of a payment reversal.",
        )
    complex_events = {
        "Cancel Goods Receipt",
        cancel,
        "Delete Purchase Order Item",
        "Record Subsequent Invoice",
        "Change Price",
        "Change Quantity",
    }
    if complex_events.intersection(names) or any(
        counts[name] > 1 for name in (invoice, goods, cleared)
    ):
        return (
            "review",
            "Check the event history",
            "Changes, reversals or multiple postings require review before matching individual entries.",
        )
    if item["category"] == "Consignment":
        return (
            "separate",
            "Separate invoice process",
            "Consignment invoices are handled outside this purchase item.",
        )
    if order not in names or invoice not in names:
        return (
            "incomplete",
            "Evidence incomplete",
            "Both order creation and an invoice receipt are needed to assess this item.",
        )
    if item["gr_required"] and goods not in names:
        if cleared in names or item["gr_based"]:
            return (
                "review",
                "Receipt evidence missing",
                "Check the recorded sequence against the goods receipt requirement.",
            )
        return (
            "waiting",
            "Awaiting goods receipt",
            "The invoice is recorded. This order requires a goods receipt and none appears in the released events.",
        )
    required = {order, invoice}
    if item["gr_required"]:
        required.add(goods)
    if item["gr_based"] and names.index(invoice) < names.index(goods):
        return (
            "review",
            "Check invoice sequence",
            "The invoice precedes the required goods receipt.",
        )
    if len({Decimal(e["value"]) for e in events if e["activity"] in required}) != 1:
        return (
            "review",
            "Check recorded values",
            "The recorded values differ. Partial posting or rounding may require reconciliation.",
        )
    if cleared in names:
        if any(names.index(name) > names.index(cleared) for name in required):
            return (
                "review",
                "Check clearance sequence",
                "A required posting follows the recorded clearance.",
            )
        return (
            "cleared",
            "Invoice cleared",
            "Clearance appears in the log. This event alone does not confirm bank settlement.",
        )
    if "Remove Payment Block" in names:
        return (
            "unblocked",
            "Payment block removed",
            "The block removal is recorded. Clearance has yet to appear.",
        )
    return (
        "matched",
        "Recorded values match",
        "The required entries agree. Neither block removal nor clearance appears in the released events.",
    )


def model_check(item, clause, port):
    """Independent local model check. A model can never authorize or modify a decision."""
    prompt = (
        "Select the exact process title for this order from the published descriptions. "
        "GR means goods receipt. Use the item's category and both flags.\\n"
        + "\n".join(f"{i}. {c['title']} — {c['text']}" for i, c in enumerate(FLOWS, 1))
        + f"\nCategory: {item['category']}. Goods receipt required: {bool(item['gr_required'])}. "
        f"GR-based verification: {bool(item['gr_based'])}. "
        f"Latest activity: {item['events'][-1]['activity']}. Return the matching title."
    )
    response = httpx.post(
        f"http://127.0.0.1:{port}/api/generate",
        json={
            "model": MODEL,
            "prompt": prompt,
            "stream": False,
            "format": {"type": "string", "enum": [flow["title"] for flow in FLOWS]},
            "options": {
                "temperature": 0,
                "seed": 7,
                "num_predict": 24,
                "num_ctx": 1024,
            },
        },
        timeout=50,
        trust_env=False,
    )
    response.raise_for_status()
    data = response.json()
    return {
        "model": MODEL,
        "input": data["prompt_eval_count"],
        "output": data["eval_count"],
        "choice": json.loads(data["response"]),
        "agrees": json.loads(data["response"]) == clause["title"],
    }


def investigate(key, through, port=None, clause=None):
    item = source.read_item(key, through)
    rule = clause or retrieve(item)
    code, title, answer = evaluate(item)
    result = {
        "item": item,
        "rule": rule,
        "status": code,
        "title": title,
        "answer": answer,
        "version": VERSION,
        "sha256": archive.SHA,
        "usage": None,
    }
    if port:
        try:
            result["usage"] = model_check(item, rule, port)
        except (httpx.HTTPError, ValueError, KeyError):
            result["model_error"] = (
                "Local model unavailable. Rules and source evidence only."
            )
    return result
