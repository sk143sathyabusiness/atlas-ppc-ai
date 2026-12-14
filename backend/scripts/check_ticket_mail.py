"""Read-only check: latest notifications and events for the newest ticket."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import supabase  # noqa: E402

code = sys.argv[1] if len(sys.argv) > 1 else "TKT-D0BDFD"
rows = supabase.select("support_tickets", params={"ticket_code": f"eq.{code}"}, limit=5)
for r in rows:
    print("ticket:", r.get("ticket_code"), r.get("created_at"), r.get("subject"))
    tid = r.get("ticket_id")
    if tid:
        ev = supabase.select(
            "support_ticket_events",
            params={"ticket_id": f"eq.{tid}"},
            order="created_at.asc",
            limit=20,
        )
        for e in ev:
            print("  event:", e.get("created_at"), e.get("event_type"), (e.get("details") or "")[:120])
notes = supabase.select("notifications", order="created_at.desc", limit=5)
for n in notes:
    print("notif:", n.get("created_at"), n.get("status"), n.get("recipient"), (n.get("subject") or "")[:60], (n.get("error") or "")[:120])
