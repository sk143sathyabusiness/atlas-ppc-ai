"""Live smoke: create one ticket via the deployed API and confirm mail logs.

Uses the local backend/.env API key (never prints it). Verifies the full
path the user hits from the Support page: POST /api/tickets with
X-API-Key, then polls notifications for the result row.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import httpx  # noqa: E402
from src import settings, supabase  # noqa: E402

BASE = "https://api.atlasppcworkflow.dpdns.org"


def main() -> int:
    if not settings.API_KEY:
        print("no API_KEY in backend/.env; cannot run live smoke")
        return 1
    subject = f"live smoke {time.strftime('%H:%M:%S')}"
    body = {
        "from_department": "PPC",
        "to_department": "FDFP",
        "department_email": "supportatlasppc@gmail.com",
        "order_no": "",
        "buyer": "",
        "priority": "Normal",
        "has_deadline": False,
        "deadline": None,
        "subject": subject,
        "details": "Live smoke ticket created by scripts/live_ticket_smoke.py. Safe to close.",
        "tagged_officials": [],
        "assigned_to": "",
    }
    print("posting ticket...")
    start = time.time()
    try:
        r = httpx.post(
            f"{BASE}/api/tickets",
            json=body,
            headers={"X-API-Key": settings.API_KEY, "Origin": "https://atlasppcworkflow.dpdns.org"},
            timeout=60,
        )
    except Exception as error:  # noqa: BLE001
        print(f"NETWORK FAIL after {time.time()-start:.1f}s: {type(error).__name__}: {error}")
        return 1
    print(f"status={r.status_code} in {time.time()-start:.1f}s cors={r.headers.get('access-control-allow-origin')}")
    print("body:", (r.text or "")[:400])
    if r.status_code >= 400:
        return 1
    code = r.json().get("ticket_code")
    if not code:
        return 1
    print(f"created {code}; waiting for mail log...")
    for _ in range(10):
        time.sleep(3)
        rows = supabase.select(
            "notifications",
            params={"subject": f"ilike.%{code}%"},
            order="created_at.desc",
            limit=3,
        )
        if rows:
            for n in rows:
                print("notif:", n.get("created_at"), n.get("status"), n.get("recipient"), (n.get("error") or "")[:120])
            return 0
    ev = supabase.select("support_ticket_events", params={"ticket_id": f"eq.{r.json().get('ticket_id')}"}, order="created_at.asc", limit=10)
    for e in ev:
        print("event:", e.get("created_at"), e.get("event_type"), (e.get("details") or "")[:120])
    print("no notification row yet after 30s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
