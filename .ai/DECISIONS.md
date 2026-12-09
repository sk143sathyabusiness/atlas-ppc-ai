# Decisions

Record date, decision, alternatives and rationale.

## 2026-12-07 (historical, from repo docs — not decided this session)
- **Split Streamlit monolith into React + FastAPI + Supabase** (ARCHITECTURE.md):
  alternatives were staying on Streamlit LAN hosting; rationale — shared DB,
  phone/tablet access, no dependence on one Windows PC.
- **PostgREST over httpx instead of supabase-py**: works in Docker and
  Cloudflare Python Workers (pure HTTP).
- **Excel stays the input format**, normalised once at ingest: factory produces
  Excel; re-parsing per page load was the latency problem.
- **Order completion = shipped_qty / po_qty**, not stage sums: stage rows repeat
  order qty per process (REPORT §10 #1).
- **Assistant answers from a compact snapshot**, read-only, no DB tool: bounds
  cost and prevents LLM writes (REPORT §4.10).
- **Legacy app retained as reference**; migration order in ARCHITECTURE §7,
  Streamlit kept running until TNA writes signed off.

## Failed approaches (recorded in REPORT §10)
- Summing stage delivered_qty for order KPIs (double counting).
- Browser upload storing only the YD sheet of the YD fabrics workbook.
- Per-request Supabase clients + per-panel dashboard calls (latency; replaced
  with pooled client, single-flight cache, one `/analytics/dashboard` call).
