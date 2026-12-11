"""Deterministic rule engine for the ATLAS production assistant.

Classifies the planner's question into one of five intents and returns a
structured answer computed directly from the loaded production data. No LLM
is used; the result is a JSON-serialisable dict with:
    answer: short verdict or number (the "lead")
    bullets: list of up to 3 evidence strings
    source_screen: which console screen holds the backing data
"""

import re
from datetime import date, timedelta
from typing import Any

from . import analytics, tna
from .normalise import normalize_order_number, normalize_text, to_number


INTENT_PATTERNS = [
    ("overdue_orders", [
        r"overdue",
        r"pastdue",
        r"lateorders?",
        r"whichorders?arebehind",
        r"whatshouldichasetoday",
    ]),
    ("ex_factory_balance", [
        r"exfactory",
        r"exf",
        r"shippingin\d+days?",
        r"duein\d+",
        r"balanceex",
        r"exbalance",
        r"exfactory\d+days?",
    ]),
    ("top_buyers", [
        r"topbuyers?",
        r"biggestbuyers?",
        r"largestbuyers?",
        r"whoarethe(top|biggest|largest)buyers?",
        r"buyerpoqty",
        r"poqtybuyer",
    ]),
    ("weakest_stage", [
        r"weakeststage",
        r"worststage",
        r"lowestcompletion",
        r"stageprogressweakest",
        r"whereisstageprogressweakest",
        r"whichstagebehind",
    ]),
    ("open_tna_by_assignee", [
        r"opentna",
        r"tnabyassignee",
        r"tnaassignedto",
        r"summariseopentna",
        r"summarizeopentna",
        r"tnasummaryby",
        r"tasksbyassignee",
    ]),
]

FALLBACK_SCREENS = {
    "overdue_orders": "Orders",
    "ex_factory_balance": "Orders",
    "top_buyers": "Orders",
    "weakest_stage": "Stages",
    "open_tna_by_assignee": "TNA",
}


def classify_intent(question: str) -> str | None:
    """Return the intent key if the question matches a known pattern."""
    text = normalize_text(question)
    for intent, patterns in INTENT_PATTERNS:
        for pat in patterns:
            if re.search(pat, text, re.IGNORECASE):
                return intent
    return None


def _format_qty(qty: float) -> str:
    return f"{qty:,.0f}"


def _format_pct(pct: float) -> str:
    return f"{pct:.1f}%"


def handle_overdue_orders() -> dict[str, Any]:
    """List orders with ex-factory date in the past and positive balance."""
    groups = analytics._groups()
    today = date.today()
    overdue = []
    for group in groups.values():
        ex_factory = group.get("ex_factory")
        if not ex_factory:
            continue
        try:
            due = date.fromisoformat(ex_factory)
        except ValueError:
            continue
        balance = group["po_qty"] - group["shipped_qty"]
        if due < today and balance > 0:
            days_late = (today - due).days
            overdue.append({
                "order_no": group["order_no"],
                "buyer": group["buyer"],
                "ex_factory": ex_factory,
                "days_late": days_late,
                "balance_qty": balance,
                "po_qty": group["po_qty"],
            })
    overdue.sort(key=lambda x: (-x["days_late"], -x["balance_qty"]))

    if not overdue:
        return {
            "answer": "No overdue orders with open balance.",
            "bullets": ["All orders with open balances have ex-factory dates today or in the future."],
            "source_screen": "Orders",
        }

    top5 = overdue[:5]
    bullets = [
        f"{o['order_no']} ({o['buyer']}): {_format_qty(o['balance_qty'])} units overdue by {o['days_late']}d (ex-factory {o['ex_factory']})"
        for o in top5
    ]
    if len(overdue) > 5:
        bullets.append(f"... and {len(overdue) - 5} more overdue orders.")

    return {
        "answer": f"{len(overdue)} overdue order(s) with open balance.",
        "bullets": bullets[:3],
        "source_screen": "Orders",
    }


def handle_ex_factory_balance() -> dict[str, Any]:
    """List orders with ex-factory within 7 days and positive balance."""
    groups = analytics._groups()
    today = date.today()
    soon = today + timedelta(days=7)
    upcoming = []
    for group in groups.values():
        ex_factory = group.get("ex_factory")
        if not ex_factory:
            continue
        try:
            due = date.fromisoformat(ex_factory)
        except ValueError:
            continue
        balance = group["po_qty"] - group["shipped_qty"]
        if today <= due <= soon and balance > 0:
            days_left = (due - today).days
            upcoming.append({
                "order_no": group["order_no"],
                "buyer": group["buyer"],
                "ex_factory": ex_factory,
                "days_left": days_left,
                "balance_qty": balance,
                "po_qty": group["po_qty"],
            })
    upcoming.sort(key=lambda x: (x["days_left"], -x["balance_qty"]))

    if not upcoming:
        return {
            "answer": "No orders shipping in the next 7 days with open balance.",
            "bullets": ["All open-balance orders have ex-factory dates beyond 7 days or no ex-factory date set."],
            "source_screen": "Orders",
        }

    top5 = upcoming[:5]
    bullets = [
        f"{o['order_no']} ({o['buyer']}): {_format_qty(o['balance_qty'])} units to ship in {o['days_left']}d (ex-factory {o['ex_factory']})"
        for o in top5
    ]
    if len(upcoming) > 5:
        bullets.append(f"... and {len(upcoming) - 5} more orders due within 7 days.")

    return {
        "answer": f"{len(upcoming)} order(s) with ex-factory <= 7 days and open balance.",
        "bullets": bullets[:3],
        "source_screen": "Orders",
    }


def handle_top_buyers() -> dict[str, Any]:
    """Top buyers by PO quantity."""
    buyers = analytics.buyer_mix(limit=10)
    if not buyers:
        return {
            "answer": "No buyer data available.",
            "bullets": ["Upload a master plan workbook to populate buyer PO quantities."],
            "source_screen": "Orders",
        }

    top5 = buyers[:5]
    bullets = [
        f"{b['buyer']}: {_format_qty(b['qty'])} PO qty across {b['orders']} order(s)"
        for b in top5
    ]
    if len(buyers) > 5:
        bullets.append(f"... and {len(buyers) - 5} more buyers.")

    return {
        "answer": f"Top {min(5, len(buyers))} buyer(s) by PO quantity.",
        "bullets": bullets[:3],
        "source_screen": "Orders",
    }


def handle_weakest_stage() -> dict[str, Any]:
    """Stage with lowest completion percentage (among stages with orders)."""
    summary = analytics.stage_summary()
    stages = summary.get("stages", [])
    cut_to_pack = summary.get("cut_to_pack")

    candidates = []
    for s in stages:
        if s["orders"] > 0:
            candidates.append({
                "source": s["source"],
                "completion_pct": s["completion_pct"],
                "ordered_qty": s["ordered_qty"],
                "delivered_qty": s["delivered_qty"],
                "balance_qty": s["balance_qty"],
                "orders": s["orders"],
            })
    if cut_to_pack and cut_to_pack["orders"] > 0:
        candidates.append({
            "source": "CUT_TO_PACK",
            "completion_pct": cut_to_pack["completion_pct"],
            "ordered_qty": cut_to_pack["ordered_qty"],
            "delivered_qty": cut_to_pack["delivered_qty"],
            "balance_qty": cut_to_pack["balance_qty"],
            "orders": cut_to_pack["orders"],
        })

    if not candidates:
        return {
            "answer": "No stage progress data available.",
            "bullets": ["Upload process status files (Yarn, YD, Greige, FDFP) to populate stage completion."],
            "source_screen": "Stages",
        }

    weakest = min(candidates, key=lambda x: x["completion_pct"])
    bullets = [
        f"{weakest['source']}: {_format_pct(weakest['completion_pct'])} complete ({_format_qty(weakest['delivered_qty'])}/{_format_qty(weakest['ordered_qty'])} units, {weakest['balance_qty']:,.0f} balance across {weakest['orders']} order(s))",
    ]
    # Add second weakest for context if exists
    others = [c for c in candidates if c["source"] != weakest["source"]]
    if others:
        second = min(others, key=lambda x: x["completion_pct"])
        bullets.append(f"Next: {second['source']} at {_format_pct(second['completion_pct'])}.")

    return {
        "answer": f"Weakest stage: {weakest['source']} at {_format_pct(weakest['completion_pct'])} completion.",
        "bullets": bullets[:3],
        "source_screen": "Stages",
    }


def handle_open_tna_by_assignee() -> dict[str, Any]:
    """Open TNA tasks grouped by assigned process."""
    tasks = tna.list_tasks(status="Pending")
    if not tasks:
        return {
            "answer": "No open TNA tasks.",
            "bullets": ["All tasks are completed or no TNA data has been created yet."],
            "source_screen": "TNA",
        }

    by_assignee: dict[str, list[dict[str, Any]]] = {}
    for task in tasks:
        assignee = task.get("assigned_process") or "Unassigned"
        by_assignee.setdefault(assignee, []).append(task)

    # Sort assignees by overdue count desc, then total count desc
    sorted_assignees = sorted(
        by_assignee.items(),
        key=lambda kv: (-sum(1 for t in kv[1] if t.get("is_overdue")), -len(kv[1]))
    )

    bullets = []
    for assignee, tlist in sorted_assignees[:5]:
        overdue_count = sum(1 for t in tlist if t.get("is_overdue"))
        total = len(tlist)
        if overdue_count:
            bullets.append(f"{assignee}: {total} open ({overdue_count} overdue)")
        else:
            bullets.append(f"{assignee}: {total} open")
    if len(sorted_assignees) > 5:
        bullets.append(f"... and {len(sorted_assignees) - 5} more assignee(s).")

    total_open = len(tasks)
    total_overdue = sum(1 for t in tasks if t.get("is_overdue"))
    answer = f"{total_open} open TNA task(s) ({total_overdue} overdue) across {len(by_assignee)} assignee(s)."

    return {
        "answer": answer,
        "bullets": bullets[:3],
        "source_screen": "TNA",
    }


HANDLERS = {
    "overdue_orders": handle_overdue_orders,
    "ex_factory_balance": handle_ex_factory_balance,
    "top_buyers": handle_top_buyers,
    "weakest_stage": handle_weakest_stage,
    "open_tna_by_assignee": handle_open_tna_by_assignee,
}


def answer_question(question: str) -> dict[str, Any]:
    """Main entry point: classify intent and run the corresponding handler."""
    intent = classify_intent(question)
    if intent and intent in HANDLERS:
        return HANDLERS[intent]()

    # Fallback: not recognised
    return {
        "answer": "I can answer: overdue orders, ex-factory <= 7 days with balance, top buyers by PO qty, weakest stage, open TNA by assignee.",
        "bullets": [
            "Try one of the quick prompts, or ask about a specific order number.",
            "Data screens: Orders, Stages, TNA, Data in.",
        ],
        "source_screen": "Orders",
    }
