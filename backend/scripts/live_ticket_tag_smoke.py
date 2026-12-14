"""Live smoke: ticket with a tagged official gets a direct mail too.

Creates one ticket (department = supportatlasppc@gmail.com, tagged =
sk143sathya@gmail.com), then polls notifications for both rows.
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
        print("no API_KEY in backend/.env")
        return 1
    subject = f"live tag smoke {time.strftime('%H:%M:%S')}"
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
        "details": "Live tagged-mail smoke. Safe to close.",
        "tagged_officials": [{"name": "Smoke Tagged", "email": "sk143sathya@gmail.com"}],
        "assigned_to": "",
    }
    r = httpx.post(
        f"{BASE}/api/tickets",
        json=body,
        headers={"X-API-Key": settings.API_KEY, "Origin": "https://atlasppcworkflow.dpdns.org"},
        timeout=60,
    )
    print(f"status={r.status_code} cors={r.headers.get('access-control-allow-origin')}")
    if r.status_code >= 400:
        print(r.text[:400])
        return 1
    data = r.json()
    code = data.get("ticket_code")
    print("created", code, "email_results:", data.get("email_results"))
    for attempt in range(12):
        time.sleep(3)
        rows = supabase.select(
            "notifications",
            params={"subject": f"ilike.%{code}%"},
            order="created_at.asc",
            limit=10,
        )
        print(f"poll {attempt+1}: {len(rows)} row(s)")
        for n in rows:
            print(" ", n.get("created_at"), n.get("status"), n.get("recipient"))
        if len(rows) >= 2:
            return 0
    ev = supabase.select(
        "support_ticket_events",
        params={"ticket_id": f"eq.{data.get('ticket_id')}"},
        order="created_at.asc",
        limit=10,
    )
    for e in ev:
        print("event:", e.get("event_type"), (e.get("details") or "")[:160])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
