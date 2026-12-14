"""Send one test email with the settings that are configured. Run locally.

Put the values in backend/.env (or your shell) first, then run from backend:

    python scripts/mail_test.py you@example.com

It picks the first channel that has settings:
1. Gmail API  (GMAIL_CLIENT_ID + GMAIL_CLIENT_SECRET + GMAIL_REFRESH_TOKEN)
2. HTTP mail API (MAIL_API_URL + MAIL_API_KEY)
3. Gmail SMTP with an app password (GMAIL_APP_PASSWORD or SMTP_PASSWORD)

Channel 3 needs a machine that can open an SMTP socket. It works on a laptop
or a server, not inside a Cloudflare Worker.
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

from src import settings  # noqa: E402
from src.services import mailer  # noqa: E402


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python scripts/mail_test.py you@example.com")
        return 2
    recipient = sys.argv[1]

    if mailer.gmail_configured():
        channel = "gmail_api"
    elif settings.MAIL_API_URL and settings.MAIL_API_KEY:
        channel = "http_api"
    elif settings.SMTP_HOST and settings.SMTP_PASSWORD:
        channel = "smtp"
    else:
        print("No mail settings found. See backend/.env.example.")
        return 1

    print("channel:", channel)
    print("from   :", settings.SMTP_FROM)
    print("to     :", recipient)
    result = mailer.send_email(
        recipient,
        "ATLAS PPC mail test",
        "This test came from the ATLAS PPC API. Mail works.",
    )
    print("result :", result)
    return 0 if result.get("status") == "sent" else 1


if __name__ == "__main__":
    sys.exit(main())
