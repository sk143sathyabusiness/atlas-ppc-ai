"""Order completion tree/flow graph helpers for the notebook.

Uses the tracked workbook flow in ``data_flow/flow_map.json`` (built by
``backend/scripts/data_flow_tracker.py``) and renders, for any order, the
stage-by-stage completion flow:

    Order -> Yarn -> Yarn dyeing (YD) -> YD weaving (YD-Wvg) -> FDFP -> Factory plan

Functions are usable from the notebook and from plain Python:

    from order_flow_graph import load_flow_map, build_flow_tree, tree_to_text, draw_tree
    payload = load_flow_map()
    tree = build_flow_tree(payload, "12045")
    print(tree_to_text(tree))

    # Interactive HTML page with clickable order list (used by the notebook):
    html = build_html(payload)

    # Optional LLM summary (needs OPENROUTER_API_KEY in .env or environment):
    print(llm_summary("12045", payload))
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FLOW_MAP_PATH = ROOT / "data_flow" / "flow_map.json"
REFERENCE_DIR = ROOT / "reference file"
HTML_PATH = ROOT / "data_flow" / "order_flow_tree.html"
TRACKER_SCRIPT = ROOT / "backend" / "scripts" / "data_flow_tracker.py"

STATUS_META = {
    "complete": {"label": "Complete", "color": "#0f8a74", "bg": "#e5f5f0", "border": "#0f8a74"},
    "in_progress": {"label": "In progress", "color": "#b26a00", "bg": "#fff4df", "border": "#d98a1f"},
    "pending": {"label": "Ordered, not delivered", "color": "#b3261e", "bg": "#fdeceb", "border": "#e2606f"},
    "recorded": {"label": "Recorded", "color": "#2f6f9c", "bg": "#eaf4fb", "border": "#2f9bc7"},
    "planned": {"label": "In plan", "color": "#2f6f9c", "bg": "#eaf4fb", "border": "#2f9bc7"},
    "not_recorded": {"label": "Not recorded", "color": "#64748b", "bg": "#f1f5f9", "border": "#94a3b8"},
}


# --------------------------------------------------------------------------
# Data loading
# --------------------------------------------------------------------------


def load_flow_map(path: Path | str | None = None) -> dict[str, Any]:
    """Load data_flow/flow_map.json. Build it from the workbooks if missing."""
    target = Path(path) if path else FLOW_MAP_PATH
    if target.exists():
        return json.loads(target.read_text(encoding="utf-8"))
    if not TRACKER_SCRIPT.exists() or not REFERENCE_DIR.is_dir():
        raise FileNotFoundError(
            f"{target} not found. Run backend/scripts/data_flow_tracker.py first."
        )
    sys.path.insert(0, str(TRACKER_SCRIPT.parent))
    from data_flow_tracker import build_tracker  # type: ignore

    payload = build_tracker(REFERENCE_DIR)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return payload


def _digits(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", str(text or "")).upper()


def find_orders(payload: dict[str, Any], query: str, limit: int = 50) -> list[dict[str, Any]]:
    """Find order rows by exact key/number first, then contains match."""
    text = _digits(query)
    if not text:
        return []
    rows = payload.get("orders", [])
    exact = [row for row in rows if _digits(row["order_key"]) == text or _digits(row["order_no"]) == text]
    if exact:
        return exact[:limit]
    matches = []
    for row in rows:
        haystack = " ".join(
            str(row.get(field) or "") for field in ("order_key", "order_no", "buyer", "design_no")
        )
        if text in _digits(haystack):
            matches.append(row)
    return matches[:limit]


# --------------------------------------------------------------------------
# Tree construction (mirrors the notebook HTML logic)
# --------------------------------------------------------------------------


def stage_status(stage_id: str, order: dict[str, Any]) -> tuple[str, str]:
    """Return (status_code, status_label) for one stage of an order."""
    stages = order.get("stages") or []
    if stage_id not in stages:
        return "not_recorded", "Not recorded"
    qty = float((order.get("qty") or {}).get(stage_id) or 0)
    delivered = float((order.get("delivered") or {}).get(stage_id) or 0)
    balance = float((order.get("balance") or {}).get(stage_id) or 0)
    statuses = (order.get("stage_status") or {}).get(stage_id) or []
    if stage_id == "yarn":
        # Yarn sheet has no quantity columns; show the recorded receipt status word.
        if statuses and statuses[0]:
            return "recorded", f"Recorded — {statuses[0]}"
        return "recorded", "Recorded"
    if stage_id == "factory_plan":
        return "planned", "In plan (cut to pack)"
    if qty > 0:
        if delivered <= 0:
            return "pending", "Ordered, not delivered"
        if balance <= 0 or delivered >= qty * 0.999:
            return "complete", "Complete"
        return "in_progress", "In progress"
    if delivered > 0:
        if balance <= 0:
            return "complete", "Complete"
        return "in_progress", "In progress"
    return "recorded", "Recorded"


def build_flow_tree(payload: dict[str, Any], order_query: str) -> dict[str, Any]:
    """Build the completion tree for one order (by key, number, buyer or design)."""
    matches = find_orders(payload, order_query, limit=5)
    if not matches:
        raise ValueError(f"No order found for {order_query!r}.")
    # Prefer an exact order-number match when several rows contain the query.
    query_key = _digits(order_query)
    order = next(
        (row for row in matches if _digits(row["order_key"]) == query_key or _digits(row["order_no"]) == query_key),
        matches[0],
    )
    stages_meta = payload.get("stages") or []
    nodes = []
    for index, stage in enumerate(stages_meta, start=1):
        stage_id = stage["id"]
        code, label = stage_status(stage_id, order)
        qty = float((order.get("qty") or {}).get(stage_id) or 0)
        delivered = float((order.get("delivered") or {}).get(stage_id) or 0)
        balance = float((order.get("balance") or {}).get(stage_id) or 0)
        present = stage_id in (order.get("stages") or [])
        pct = round(delivered / qty * 100, 1) if qty > 0 and stage_id not in ("factory_plan",) else None
        nodes.append({
            "index": index,
            "stage": stage_id,
            "label": f"{index}. {stage['name']}",
            "present": present,
            "status": code,
            "status_label": label,
            "qty": qty,
            "delivered": delivered,
            "balance": balance,
            "pct": pct,
            "rows": int((order.get("stage_rows") or {}).get(stage_id) or 0),
            "sheets": list((order.get("stage_sheets") or {}).get(stage_id) or []),
            "status_notes": list((order.get("stage_status") or {}).get(stage_id) or []),
        })
    stages_seen = len(order.get("stages") or [])
    reached = order.get("reached_stage") or ""
    stage_labels = {stage["id"]: stage["name"] for stage in stages_meta}
    return {
        "order": order,
        "nodes": nodes,
        "reached_stage": reached,
        "reached_label": stage_labels.get(reached, "—"),
        "stages_seen": stages_seen,
        "total_stages": len(stages_meta),
        "progress_pct": round(stages_seen / len(stages_meta) * 100, 1) if stages_meta else 0.0,
    }


def _qty(value: float) -> str:
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}"


def tree_to_text(tree: dict[str, Any]) -> str:
    """Plain-text tree of the order completion flow."""
    order = tree["order"]
    lines = [
        f"ORDER {order.get('order_no') or order.get('order_key')}  ·  buyer {order.get('buyer') or '—'}"
        f"  ·  design {order.get('design_no') or '—'}",
        f"Reached stage: {tree['reached_label']}  ·  {tree['stages_seen']}/{tree['total_stages']} stages seen"
        f"  ·  flow coverage {tree['progress_pct']}%",
        "",
    ]
    for index, node in enumerate(tree["nodes"]):
        last = index == len(tree["nodes"]) - 1
        connector = "└── " if last else "├── "
        lines.append(
            f"{connector}{node['label']}  [{node['status_label']}]"
        )
        prefix = "    " if last else "│   "
        if node["present"]:
            details = []
            if node["qty"]:
                details.append(f"ordered {_qty(node['qty'])}")
            if node["delivered"]:
                details.append(f"delivered {_qty(node['delivered'])}")
            if node["balance"]:
                details.append(f"balance {_qty(node['balance'])}")
            if node["pct"] is not None:
                details.append(f"completion {node['pct']}%")
            if details:
                lines.append(prefix + "    " + " · ".join(details))
            if node["status_notes"] and node["stage"] != "yarn":
                lines.append(prefix + "    status words: " + ", ".join(node["status_notes"]))
            if node["sheets"]:
                lines.append(prefix + "    sheets: " + ", ".join(node["sheets"]))
        else:
            lines.append(prefix + "    (not in this workbook data)")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Matplotlib tree drawing
# --------------------------------------------------------------------------


def draw_tree(tree: dict[str, Any]):
    """Draw the order completion flow as a matplotlib figure and return it."""
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

    order = tree["order"]
    nodes = tree["nodes"]
    count = len(nodes) or 1
    fig_width = max(12, 3.0 * count + 1.5)
    fig, ax = plt.subplots(figsize=(fig_width, 6.4))
    ax.set_xlim(0, fig_width)
    ax.set_ylim(0, 6.4)
    ax.axis("off")

    # Header box
    header = (
        f"ORDER {order.get('order_no') or order.get('order_key')}\n"
        f"Buyer: {order.get('buyer') or '—'}   Design: {str(order.get('design_no') or '—')[:34]}\n"
        f"Reached: {tree['reached_label']}   ·   {tree['stages_seen']}/{tree['total_stages']} stages   ·   "
        f"coverage {tree['progress_pct']}%"
    )
    ax.add_patch(
        FancyBboxPatch(
            (0.4, 5.05), fig_width - 0.8, 1.05,
            boxstyle="round,pad=0.02,rounding_size=0.12",
            linewidth=1.4, edgecolor="#16302b", facecolor="#eef8f4",
        )
    )
    ax.text(0.65, 5.58, header, fontsize=10.5, va="center", ha="left", color="#16302b", family="DejaVu Sans")

    box_w = (fig_width - 0.6 - 0.45 * (count - 1)) / count
    box_h = 2.9
    box_y = 1.55
    centers = []
    for index, node in enumerate(nodes):
        x = 0.3 + index * (box_w + 0.45)
        centers.append((x + box_w / 2, box_y + box_h / 2))
        meta = STATUS_META.get(node["status"], STATUS_META["not_recorded"])
        ax.add_patch(
            FancyBboxPatch(
                (x, box_y), box_w, box_h,
                boxstyle="round,pad=0.02,rounding_size=0.12",
                linewidth=1.8, edgecolor=meta["border"], facecolor=meta["bg"],
            )
        )
        # Stage title
        title = node["label"]
        if len(title) > 30:
            title = title[:29] + "…"
        ax.text(x + 0.14, box_y + box_h - 0.26, title, fontsize=9.4, fontweight="bold",
                va="top", ha="left", color="#16302b")
        # Status pill
        ax.text(x + 0.14, box_y + box_h - 0.60, node["status_label"], fontsize=8.6,
                va="top", ha="left", color=meta["color"], fontweight="bold")
        # Numbers and sheets
        lines: list[str] = []
        if node["present"]:
            if node["qty"]:
                lines.append(f"ordered   {_qty(node['qty'])}")
            if node["delivered"] and node["stage"] not in ("factory_plan",):
                lines.append(f"delivered {_qty(node['delivered'])}")
            if node["balance"] and node["stage"] not in ("factory_plan",):
                lines.append(f"balance   {_qty(node['balance'])}")
            if node["pct"] is not None:
                lines.append(f"completion {node['pct']}%")
            if not lines:
                lines.append("no quantity columns")
        else:
            lines.append("not in this workbook data")
        # Coverage bar (delivered / ordered) sits under the numbers.
        body = "\n".join(lines)
        ax.text(x + 0.14, box_y + box_h - 0.95, body, fontsize=8.3, va="top", ha="left",
                color="#1f2937", linespacing=1.45)
        sheets_text = ", ".join(node["sheets"][:5]) + (" …" if len(node["sheets"]) > 5 else "")
        if sheets_text:
            ax.text(x + 0.14, box_y + 0.62, "Sheets: " + sheets_text, fontsize=7.3, va="top",
                    ha="left", color="#475569", wrap=True)
        if node["status_notes"] and node["stage"] != "yarn":
            ax.text(x + 0.14, box_y + 0.28, "Status: " + ", ".join(node["status_notes"])[:44],
                    fontsize=7.2, va="top", ha="left", color="#475569")

    # Arrows between stage boxes
    for index in range(len(nodes) - 1):
        x_a = centers[index][0] + box_w / 2 + 0.04
        x_b = centers[index + 1][0] - box_w / 2 - 0.04
        done = nodes[index]["present"] and nodes[index + 1]["present"]
        arrow = FancyArrowPatch(
            (x_a, centers[index][1]), (x_b, centers[index][1]),
            arrowstyle="-|>", mutation_scale=14, linewidth=1.8 if done else 1.2,
            color="#0f8a74" if done else "#94a3b8",
            linestyle="-" if done else "--",
        )
        ax.add_patch(arrow)
    plt.tight_layout()
    return fig


# --------------------------------------------------------------------------
# Interactive HTML (order picker + completion tree)
# --------------------------------------------------------------------------


def _compact_orders(payload: dict[str, Any]) -> list[dict[str, Any]]:
    orders = []
    for row in payload.get("orders", []):
        orders.append({
            "k": row.get("order_key", ""),
            "n": row.get("order_no") or row.get("order_key", ""),
            "b": row.get("buyer") or "",
            "d": row.get("design_no") or "",
            "st": row.get("stages") or [],
            "rs": row.get("reached_stage") or "",
            "sc": row.get("stage_count") or 0,
            "rows": row.get("rows") or 0,
            "q": row.get("qty") or {},
            "dl": row.get("delivered") or {},
            "bl": row.get("balance") or {},
            "ss": row.get("stage_sheets") or {},
            "sts": row.get("stage_status") or {},
            "srows": row.get("stage_rows") or {},
            "sheets": row.get("sheets") or [],
        })
    return orders


def build_html(payload: dict[str, Any], default_order: str | None = None) -> str:
    """Build a self-contained HTML page with clickable order list and tree flow."""
    orders = _compact_orders(payload)
    stages = [
        {"id": stage["id"], "name": stage["name"]}
        for stage in (payload.get("stages") or [])
    ]
    summary = payload.get("summary") or {}
    sheet_rows = [
        {
            "w": row.get("workbook", ""), "s": row.get("sheet", ""),
            "r": row.get("role_label", ""), "st": row.get("stage_label", "—"),
            "rows": row.get("data_rows", 0), "rec": row.get("records", 0),
            "o": (row.get("keys") or {}).get("orders", 0),
            "b": (row.get("keys") or {}).get("buyers", 0),
            "q": row.get("qty") or {}, "t": 1 if row.get("app_tracked") else 0,
            "n": row.get("note", ""),
        }
        for row in (payload.get("sheets") or [])
    ]
    data_payload = {
        "stages": stages,
        "orders": orders,
        "defaultOrder": default_order or "",
        "summary": {
            "workbooks": summary.get("workbooks", 0),
            "sheets": summary.get("sheets", 0),
            "tracked_sheets": summary.get("tracked_sheets", 0),
            "records": summary.get("records", 0),
            "records_without_order": summary.get("records_without_order", 0),
            "distinct_orders": summary.get("distinct_orders", 0),
            "full_chain_orders": summary.get("full_chain_orders", 0),
            "single_stage_orders": summary.get("single_stage_orders", 0),
            "stage_funnel": summary.get("stage_funnel") or [],
            "stage_links": summary.get("stage_links") or [],
            "orders_by_stage_count": summary.get("orders_by_stage_count") or {},
        },
        "sheetsInfo": sheet_rows,
        "gaps": (payload.get("gaps") or {}).get("notes") or [],
        "generatedAt": payload.get("generated_at") or "",
    }
    data_json = json.dumps(data_payload, separators=(",", ":")).replace("</", "<\\/")

    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Order completion flow</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; font-family: "Segoe UI", system-ui, -apple-system, Arial, sans-serif; color: #16302b; background: #f5faf7; }
  .wrap { display: grid; grid-template-columns: 320px minmax(0, 1fr); min-height: 100vh; }
  @media (max-width: 860px) { .wrap { grid-template-columns: 1fr; } .side { max-height: 42vh; } }
  .side { border-right: 1px solid #dfede7; background: #ffffff; display: flex; flex-direction: column; min-height: 0; }
  .side-head { padding: 14px 14px 10px; border-bottom: 1px solid #edf4f1; }
  .side-head h1 { font-size: 15px; margin: 0 0 4px; letter-spacing: 0.01em; }
  .side-head p { font-size: 11.5px; color: #64748b; margin: 0 0 10px; line-height: 1.4; }
  #q { width: 100%; padding: 8px 10px; border: 1px solid #cfded8; border-radius: 8px; font-size: 13px; outline: none; }
  #q:focus { border-color: #0f8a74; box-shadow: 0 0 0 2px rgba(15,138,116,0.15); }
  #count { font-size: 11px; color: #64748b; margin-top: 6px; }
  #list { overflow-y: auto; padding: 6px 8px 14px; flex: 1; }
  .item { display: block; width: 100%; text-align: left; border: 1px solid transparent; background: transparent; border-radius: 8px; padding: 7px 9px; margin: 2px 0; cursor: pointer; }
  .item:hover { background: #f0f8f5; border-color: #d7eae3; }
  .item.active { background: #e5f5f0; border-color: #0f8a74; }
  .item .row1 { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; }
  .item .ono { font-weight: 600; font-size: 13px; }
  .item .stage { font-size: 10.5px; color: #0f8a74; white-space: nowrap; }
  .item .row2 { font-size: 11px; color: #64748b; margin-top: 1px; }
  .main { padding: 18px 22px 40px; min-width: 0; }
  .main h2 { font-size: 20px; margin: 0 0 2px; }
  .main .sub { font-size: 12.5px; color: #64748b; margin-bottom: 14px; }
  .empty { border: 1px dashed #b9d3ca; border-radius: 12px; padding: 34px; text-align: center; color: #64748b; font-size: 13px; background: #fff; }
  .card { background: #fff; border: 1px solid #dfede7; border-radius: 12px; padding: 14px 16px; margin-bottom: 14px; box-shadow: 0 1px 2px rgba(22,48,43,0.04); }
  .order-head { display: flex; flex-wrap: wrap; gap: 18px; align-items: flex-start; justify-content: space-between; }
  .order-head .big { font-size: 22px; font-weight: 700; letter-spacing: 0.01em; }
  .meta { font-size: 12px; color: #475569; line-height: 1.65; }
  .meta b { color: #16302b; font-weight: 600; }
  .kpis { display: flex; gap: 10px; flex-wrap: wrap; }
  .kpi { border: 1px solid #dfede7; border-radius: 10px; padding: 8px 12px; min-width: 104px; background: #f8fcfa; }
  .kpi .k { font-size: 10px; text-transform: uppercase; letter-spacing: 0.06em; color: #64748b; }
  .kpi .v { font-size: 17px; font-weight: 700; margin-top: 2px; }
  .flow { display: flex; align-items: stretch; gap: 0; overflow-x: auto; padding: 4px 2px 8px; }
  .node { flex: 1 0 200px; max-width: 260px; border: 1.6px solid #94a3b8; border-radius: 11px; padding: 10px 11px; background: #f1f5f9; position: relative; }
  .node .idx { font-size: 10px; text-transform: uppercase; letter-spacing: 0.07em; color: #64748b; }
  .node .name { font-size: 13px; font-weight: 700; margin: 2px 0 4px; line-height: 1.25; }
  .node .pill { display: inline-block; font-size: 10.5px; font-weight: 600; padding: 2px 8px; border-radius: 999px; margin-bottom: 6px; }
  .node .nums { font-size: 11.5px; line-height: 1.55; color: #1f2937; }
  .node .nums div { display: flex; justify-content: space-between; gap: 8px; }
  .node .nums span:last-child { font-variant-numeric: tabular-nums; font-weight: 600; }
  .node .bar { height: 5px; border-radius: 999px; background: rgba(22,48,43,0.09); margin: 7px 0 6px; overflow: hidden; }
  .node .bar > i { display: block; height: 100%; border-radius: 999px; }
  .node .sheets { font-size: 10.5px; color: #475569; line-height: 1.4; word-break: break-word; }
  .arrow { flex: 0 0 34px; display: flex; align-items: center; justify-content: center; font-size: 18px; color: #94a3b8; }
  .arrow.on { color: #0f8a74; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  th { text-align: left; font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.05em; color: #64748b; border-bottom: 1px solid #dfede7; padding: 7px 8px; }
  td { border-bottom: 1px solid #f0f6f4; padding: 7px 8px; vertical-align: top; }
  td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
  .badge { display: inline-block; font-size: 10.5px; font-weight: 600; padding: 1px 8px; border-radius: 999px; white-space: nowrap; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .chip { font-size: 11px; border: 1px solid #dfede7; background: #f8fcfa; border-radius: 999px; padding: 3px 9px; }
  .muted { color: #64748b; }
  .tabs { display: flex; gap: 6px; margin-bottom: 14px; border-bottom: 1px solid #dfede7; padding-bottom: 8px; flex-wrap: wrap; }
  .tab { border: 1px solid #dfede7; background: #fff; color: #16302b; font-size: 12.5px; font-weight: 600; padding: 6px 14px; border-radius: 999px; cursor: pointer; }
  .tab:hover { background: #f0f8f5; }
  .tab.active { background: #0f8a74; border-color: #0f8a74; color: #fff; }
  .kpi-grid { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 14px; }
  .sheet-wrap { overflow-x: auto; }
  .note-list { margin: 0; padding-left: 18px; font-size: 12px; color: #475569; line-height: 1.65; }
</style>
</head>
<body>
<div class="wrap">
  <aside class="side">
    <div class="side-head">
      <h1>Order completion flow</h1>
      <p>Click any order to see its stage-by-stage completion tree.</p>
      <input id="q" type="search" placeholder="Search order, buyer or design" autocomplete="off">
      <div id="count"></div>
    </div>
    <div id="list"></div>
  </aside>
  <main class="main">
    <div class="tabs">
      <button type="button" class="tab active" id="tabFlow">Order flow</button>
      <button type="button" class="tab" id="tabSystem">System summary</button>
    </div>
    <div id="viewSystem" style="display:none"></div>
    <div id="viewFlow">
      <h2 id="title">Select an order</h2>
      <div class="sub" id="subtitle">Yarn → Yarn dyeing (YD) → YD weaving (YD-Wvg) → FDFP → Factory plan</div>
      <div class="empty" id="placeholder">Pick an order from the list on the left.</div>
      <div id="detail" style="display:none"></div>
    </div>
  </main>
</div>
<script id="flow-data" type="application/json">__DATA__</script>
<script>
(function () {
  var PAYLOAD = JSON.parse(document.getElementById("flow-data").textContent);
  var STAGES = PAYLOAD.stages;
  var ORDERS = PAYLOAD.orders;
  var STAGE_LABEL = {};
  STAGES.forEach(function (s) { STAGE_LABEL[s.id] = s.name; });
  var STYLE = {
    complete:      { label: "Complete",              color: "#0f8a74", bg: "#e5f5f0", border: "#0f8a74" },
    in_progress:   { label: "In progress",           color: "#b26a00", bg: "#fff4df", border: "#d98a1f" },
    pending:       { label: "Ordered, not delivered", color: "#b3261e", bg: "#fdeceb", border: "#e2606f" },
    recorded:      { label: "Recorded",              color: "#2f6f9c", bg: "#eaf4fb", border: "#2f9bc7" },
    planned:       { label: "In plan",               color: "#2f6f9c", bg: "#eaf4fb", border: "#2f9bc7" },
    not_recorded:  { label: "Not recorded",          color: "#64748b", bg: "#f1f5f9", border: "#94a3b8" }
  };
  var activeIndex = -1;
  var visible = [];

  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function fmt(n) {
    n = Number(n || 0);
    return n.toLocaleString("en-US", { maximumFractionDigits: 2 });
  }
  function stageStatus(order, id) {
    var present = (order.st || []).indexOf(id) >= 0;
    if (!present) return { code: "not_recorded", label: "Not recorded" };
    var qty = Number((order.q || {})[id] || 0);
    var dl = Number((order.dl || {})[id] || 0);
    var bl = Number((order.bl || {})[id] || 0);
    var words = (order.sts || {})[id] || [];
    if (id === "yarn") return { code: "recorded", label: words[0] ? ("Recorded — " + words[0]) : "Recorded" };
    if (id === "factory_plan") return { code: "planned", label: "In plan (cut to pack)" };
    if (qty > 0) {
      if (dl <= 0) return { code: "pending", label: "Ordered, not delivered" };
      if (bl <= 0 || dl >= qty * 0.999) return { code: "complete", label: "Complete" };
      return { code: "in_progress", label: "In progress" };
    }
    if (dl > 0) return bl <= 0 ? { code: "complete", label: "Complete" } : { code: "in_progress", label: "In progress" };
    return { code: "recorded", label: "Recorded" };
  }
  function nodeHtml(order, stage, index) {
    var id = stage.id;
    var st = stageStatus(order, id);
    var style = STYLE[st.code];
    var present = (order.st || []).indexOf(id) >= 0;
    var qty = Number((order.q || {})[id] || 0);
    var dl = Number((order.dl || {})[id] || 0);
    var bl = Number((order.bl || {})[id] || 0);
    var sheets = (order.ss || {})[id] || [];
    var rows = Number((order.srows || {})[id] || 0);
    var html = '<div class="node" style="background:' + style.bg + ';border-color:' + style.border + '">';
    html += '<div class="idx">Stage ' + (index + 1) + '</div>';
    html += '<div class="name">' + esc(stage.name) + '</div>';
    html += '<span class="pill" style="background:' + style.border + '22;color:' + style.color + '">' + esc(st.label) + '</span>';
    html += '<div class="nums">';
    if (present) {
      if (id === "yarn" || id === "factory_plan") {
        if (qty) html += '<div><span>planned qty</span><span>' + fmt(qty) + '</span></div>';
        html += '<div><span>rows in stage</span><span>' + fmt(rows) + '</span></div>';
      } else {
        html += '<div><span>ordered</span><span>' + fmt(qty) + '</span></div>';
        html += '<div><span>delivered</span><span>' + fmt(dl) + '</span></div>';
        html += '<div><span>balance</span><span>' + fmt(bl) + '</span></div>';
        if (qty > 0) {
          var pct = Math.max(0, Math.min(100, dl / qty * 100));
          html += '</div><div class="bar"><i style="width:' + pct.toFixed(1) + '%;background:' + style.border + '"></i></div><div class="nums">';
          html += '<div><span>completion</span><span>' + pct.toFixed(1) + '%</span></div>';
        }
      }
    } else {
      html += '<div class="muted">Not in this workbook data</div>';
    }
    html += '</div>';
    if (sheets.length) html += '<div class="sheets"><b>Sheets:</b> ' + esc(sheets.join(", ")) + '</div>';
    html += '</div>';
    return html;
  }
  function renderSystem() {
    var view = document.getElementById("viewSystem");
    var s = PAYLOAD.summary || {};
    var html = '<h2>System summary</h2>';
    html += '<div class="sub">All three workbooks and all sheets. Generated ' + esc(PAYLOAD.generatedAt || "—") + '</div>';
    html += '<div class="kpi-grid">';
    function kpi(label, value) {
      return '<div class="kpi"><div class="k">' + esc(label) + '</div><div class="v">' + esc(value) + '</div></div>';
    }
    html += kpi("Workbooks", s.workbooks || 0);
    html += kpi("Sheets", (s.sheets || 0) + " (" + (s.tracked_sheets || 0) + " tracked)");
    html += kpi("Records", fmt(s.records || 0));
    html += kpi("Orders", fmt(s.distinct_orders || 0));
    html += kpi("All 5 stages", fmt(s.full_chain_orders || 0));
    html += kpi("One stage only", fmt(s.single_stage_orders || 0));
    html += kpi("Rows without order no", fmt(s.records_without_order || 0));
    html += '</div>';

    html += '<div class="card"><div class="meta" style="margin-bottom:8px"><b>Stage funnel</b></div><div class="sheet-wrap"><table><thead><tr>';
    html += '<th>Stage</th><th class="num">Orders seen</th><th class="num">Entered from previous</th><th class="num">% of previous</th></tr></thead><tbody>';
    (s.stage_funnel || []).forEach(function (row) {
      var entered = row.entered_from_previous == null ? "—" : fmt(row.entered_from_previous);
      var pct = row.pct_of_previous == null ? "—" : row.pct_of_previous + "%";
      html += '<tr><td><b>' + esc(STAGE_LABEL[row.stage] || row.stage) + '</b></td><td class="num">' + fmt(row.orders) + '</td>';
      html += '<td class="num">' + entered + '</td><td class="num">' + pct + '</td></tr>';
    });
    html += '</tbody></table></div></div>';

    html += '<div class="card"><div class="meta" style="margin-bottom:8px"><b>All sheets</b> (' + (PAYLOAD.sheetsInfo || []).length + ')</div><div class="sheet-wrap"><table><thead><tr>';
    html += '<th>Workbook</th><th>Sheet</th><th>Role</th><th>Flow stage</th><th class="num">Rows</th><th class="num">Records</th><th class="num">Orders</th><th class="num">Ordered qty</th><th class="num">Delivered</th><th class="num">Balance</th><th>App ingest</th></tr></thead><tbody>';
    (PAYLOAD.sheetsInfo || []).forEach(function (sh) {
      var q = sh.q || {};
      html += '<tr><td>' + esc(sh.w) + '</td><td><b>' + esc(sh.s) + '</b></td><td>' + esc(sh.r) + '</td><td>' + esc(sh.st) + '</td>';
      html += '<td class="num">' + fmt(sh.rows) + '</td><td class="num">' + fmt(sh.rec) + '</td><td class="num">' + fmt(sh.o) + '</td>';
      html += '<td class="num">' + fmt(q.ordered) + '</td><td class="num">' + fmt(q.delivered) + '</td><td class="num">' + fmt(q.balance) + '</td>';
      html += '<td>' + (sh.t ? "yes" : "no") + '</td></tr>';
    });
    html += '</tbody></table></div></div>';

    if ((PAYLOAD.gaps || []).length) {
      html += '<div class="card"><div class="meta" style="margin-bottom:6px"><b>Notes and gaps</b></div><ul class="note-list">';
      PAYLOAD.gaps.forEach(function (note) { html += '<li>' + esc(note) + '</li>'; });
      html += '</ul></div>';
    }
    view.innerHTML = html;
  }
  function showTab(which) {
    var system = which === "system";
    document.getElementById("viewSystem").style.display = system ? "block" : "none";
    document.getElementById("viewFlow").style.display = system ? "none" : "block";
    document.getElementById("tabSystem").className = "tab" + (system ? " active" : "");
    document.getElementById("tabFlow").className = "tab" + (system ? "" : " active");
  }
  document.getElementById("tabSystem").addEventListener("click", function () { showTab("system"); });
  document.getElementById("tabFlow").addEventListener("click", function () { showTab("flow"); });
  renderSystem();

  function renderOrder(order) {
    document.getElementById("placeholder").style.display = "none";
    var detail = document.getElementById("detail");
    detail.style.display = "block";
    document.getElementById("title").textContent = "Order " + (order.n || order.k);
    var stagesSeen = (order.st || []).length;
    var reached = STAGE_LABEL[order.rs] || "—";
    var coverage = STAGES.length ? Math.round(stagesSeen / STAGES.length * 1000) / 10 : 0;
    var html = "";
    html += '<div class="card"><div class="order-head">';
    html += '<div><div class="big">' + esc(order.n || order.k) + '</div>';
    html += '<div class="meta">Buyer: <b>' + esc(order.b || "—") + '</b> · Design: <b>' + esc(order.d || "—") + '</b><br>Reached stage: <b>' + esc(reached) + '</b></div></div>';
    html += '<div class="kpis">';
    html += '<div class="kpi"><div class="k">Stages seen</div><div class="v">' + stagesSeen + ' / ' + STAGES.length + '</div></div>';
    html += '<div class="kpi"><div class="k">Flow coverage</div><div class="v">' + coverage + '%</div></div>';
    html += '<div class="kpi"><div class="k">Rows</div><div class="v">' + fmt(order.rows) + '</div></div>';
    html += '<div class="kpi"><div class="k">Sheets</div><div class="v">' + (order.sheets || []).length + '</div></div>';
    html += '</div></div></div>';

    html += '<div class="card"><div class="flow">';
    STAGES.forEach(function (stage, index) {
      html += nodeHtml(order, stage, index);
      if (index < STAGES.length - 1) {
        var a = (order.st || []).indexOf(stage.id) >= 0;
        var b = (order.st || []).indexOf(STAGES[index + 1].id) >= 0;
        html += '<div class="arrow' + (a && b ? ' on' : '') + '">→</div>';
      }
    });
    html += '</div></div>';

    html += '<div class="card"><table><thead><tr><th>Stage</th><th>Status</th><th class="num">Ordered</th><th class="num">Delivered</th><th class="num">Balance</th><th class="num">Completion</th><th>Sheets in stage</th></tr></thead><tbody>';
    STAGES.forEach(function (stage) {
      var st = stageStatus(order, stage.id);
      var style = STYLE[st.code];
      var present = (order.st || []).indexOf(stage.id) >= 0;
      var qty = Number((order.q || {})[stage.id] || 0);
      var dl = Number((order.dl || {})[stage.id] || 0);
      var bl = Number((order.bl || {})[stage.id] || 0);
      var sheets = (order.ss || {})[stage.id] || [];
      var pct = (qty > 0 && stage.id !== "factory_plan" && stage.id !== "yarn") ? (dl / qty * 100).toFixed(1) + "%" : "—";
      html += '<tr><td><b>' + esc(stage.name) + '</b></td>';
      html += '<td><span class="badge" style="background:' + style.bg + ';color:' + style.color + ';border:1px solid ' + style.border + '">' + esc(st.label) + '</span></td>';
      if (present) {
        html += '<td class="num">' + fmt(qty) + '</td><td class="num">' + fmt(dl) + '</td><td class="num">' + fmt(bl) + '</td><td class="num">' + pct + '</td>';
        html += '<td>' + esc(sheets.join(", ") || "—") + '</td>';
      } else {
        html += '<td class="num">—</td><td class="num">—</td><td class="num">—</td><td class="num">—</td><td class="muted">Not in this workbook data</td>';
      }
      html += '</tr>';
    });
    html += '</tbody></table></div>';

    html += '<div class="card"><div class="meta" style="margin-bottom:8px"><b>All sheets where this order appears</b></div><div class="chips">';
    (order.sheets || []).forEach(function (sheet) { html += '<span class="chip">' + esc(sheet) + '</span>'; });
    html += '</div></div>';
    detail.innerHTML = html;
  }
  function renderList() {
    var q = document.getElementById("q").value.trim().toLowerCase();
    var qq = q.replace(/[^a-z0-9]/g, "");
    visible = [];
    for (var i = 0; i < ORDERS.length; i += 1) {
      var o = ORDERS[i];
      if (q) {
        var hay = (o.n + " " + o.k + " " + o.b + " " + o.d).toLowerCase();
        var hay2 = hay.replace(/[^a-z0-9]/g, "");
        if (hay.indexOf(q) < 0 && hay2.indexOf(qq) < 0) continue;
      }
      visible.push(i);
      if (visible.length >= 300) break;
    }
    var list = document.getElementById("list");
    list.innerHTML = "";
    visible.forEach(function (idx) {
      var o = ORDERS[idx];
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "item" + (idx === activeIndex ? " active" : "");
      btn.innerHTML = '<div class="row1"><span class="ono">' + esc(o.n || o.k) + '</span>' +
        '<span class="stage">' + esc(STAGE_LABEL[o.rs] || o.rs || "—") + '</span></div>' +
        '<div class="row2">Buyer ' + esc(o.b || "—") + ' · ' + esc(o.sc) + '/' + STAGES.length + ' stages</div>';
      btn.addEventListener("click", function () { select(idx); });
      list.appendChild(btn);
    });
    document.getElementById("count").textContent =
      visible.length + (visible.length >= 300 ? "+" : "") + " of " + ORDERS.length + " orders";
  }
  function select(idx) {
    activeIndex = idx;
    renderOrder(ORDERS[idx]);
    var items = document.querySelectorAll(".item");
    visible.forEach(function (orderIdx, pos) {
      if (items[pos]) items[pos].className = "item" + (orderIdx === idx ? " active" : "");
    });
  }
  document.getElementById("q").addEventListener("input", renderList);
  renderList();
  var initial = -1;
  if (PAYLOAD.defaultOrder) {
    var dq = PAYLOAD.defaultOrder.replace(/[^A-Za-z0-9]/g, "").toUpperCase();
    for (var i = 0; i < ORDERS.length; i += 1) {
      if (String(ORDERS[i].k).replace(/[^A-Za-z0-9]/g, "").toUpperCase() === dq) { initial = i; break; }
    }
  }
  if (initial < 0) {
    for (var j = 0; j < ORDERS.length; j += 1) { if (ORDERS[j].sc === STAGES.length) { initial = j; break; } }
  }
  if (initial >= 0) select(initial);
})();
</script>
</body>
</html>
""".replace("__DATA__", data_json)


def write_html_file(payload: dict[str, Any] | None = None, path: Path | str | None = None) -> Path:
    payload = payload or load_flow_map()
    target = Path(path) if path else HTML_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(build_html(payload), encoding="utf-8")
    return target


# --------------------------------------------------------------------------
# Optional LLM summary (OpenRouter, same key as the Streamlit app)
# --------------------------------------------------------------------------


def _env_value(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if value:
        return value
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            if key.strip() == name:
                return val.strip().strip('"').strip("'")
    return ""


def llm_summary(order_query: str, payload: dict[str, Any] | None = None, model: str | None = None) -> str:
    """Ask an OpenRouter model for a short completion summary for one order.

    Turns on only when OPENROUTER_API_KEY is set (environment or .env).
    Returns a plain-text message instead of raising when the key is missing.
    """
    payload = payload or load_flow_map()
    tree = build_flow_tree(payload, order_query)
    order = tree["order"]
    key = _env_value("OPENROUTER_API_KEY")
    if not key:
        return "OPENROUTER_API_KEY is not set. Add it to .env or the environment to turn on the LLM summary."
    compact = {
        "order": order.get("order_no") or order.get("order_key"),
        "buyer": order.get("buyer"),
        "design": order.get("design_no"),
        "reached_stage": tree["reached_label"],
        "stages_seen": f"{tree['stages_seen']} of {tree['total_stages']}",
        "flow_coverage_pct": tree["progress_pct"],
        "stages": [
            {
                "stage": node["label"],
                "status": node["status_label"],
                "ordered_qty": node["qty"],
                "delivered_qty": node["delivered"],
                "balance_qty": node["balance"],
                "completion_pct": node["pct"],
                "sheets": node["sheets"],
            }
            for node in tree["nodes"]
        ],
    }
    body = json.dumps({
        "model": model or _env_value("OPENROUTER_MODEL") or "openai/gpt-4o-mini",
        "temperature": 0.2,
        "max_tokens": 320,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a PPC production planner. You read one order's stage flow data "
                    "(sheets from yarn, dyeing, weaving, FDFP and factory plan) and answer in "
                    "4 short bullet lines: current completion state, what is pending, what the "
                    "numbers show, and one next action. Use only the numbers given. Do not "
                    "invent data."
                ),
            },
            {
                "role": "user",
                "content": "Summarise this order's completion state:\n" + json.dumps(compact, indent=2),
            },
        ],
    }).encode("utf-8")
    request = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://atlasppcworkflow.dpdns.org",
            "X-Title": "ATLAS PPC order flow",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data = json.loads(response.read().decode("utf-8"))
        return (data.get("choices") or [{}])[0].get("message", {}).get("content", "").strip() or "(empty LLM reply)"
    except Exception as exc:  # pragma: no cover - network dependent
        return f"LLM summary failed: {exc}"


def main() -> int:
    payload = load_flow_map()
    export_html = write_html_file(payload)
    print(f"Wrote {export_html}")
    orders = payload.get("orders") or []
    full = [row for row in orders if row.get("stage_count") == len(payload.get("stages") or [])]
    print(f"Orders: {len(orders):,}   full-chain orders: {len(full):,}")
    if full:
        print(tree_to_text(build_flow_tree(payload, full[0]["order_key"])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
