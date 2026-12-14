"""Get a Gmail refresh token for the ATLAS API. Run this one time.

A Cloudflare Worker cannot open an SMTP socket, so Gmail sending uses the
Gmail API over HTTPS. That needs three values: a client id, a client secret
and a refresh token. This script gets the refresh token for you.

Before you run it:
1. Open https://console.cloud.google.com/ and create a project (free).
2. APIs and services -> Enable APIs -> "Gmail API" -> Enable.
3. APIs and services -> Credentials -> Create credentials
   -> OAuth client ID -> Application type "Desktop app" -> Create.
4. Copy the client id and the client secret.

Then run, from the backend folder:

    python scripts/gmail_token.py ^
        --client-id "1234.apps.googleusercontent.com" ^
        --client-secret "GOCSPX-..."

Sign in with the sending account (supportatlasppc@gmail.com) and allow
"Send email on your behalf". The script saves the client id, the client
secret and the new refresh token in backend/.env (git does not upload
that file). You do not need to copy or store them yourself.

Next, put the three values on the Worker (one command):

    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\\set-gmail-secrets.ps1

Add --to someone@example.com to send one test email with the new token.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.parse
import urllib.request
import webbrowser
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
SCOPE = "https://www.googleapis.com/auth/gmail.send"
REDIRECT = "http://127.0.0.1:8765/"
PORT = 8765

_code = {"value": ""}


def save_to_env(name: str, value: str) -> Path:
    """Write or replace one line NAME=value in backend/.env."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    prefix = name + "="
    for index, line in enumerate(lines):
        if line.startswith(prefix):
            lines[index] = prefix + value
            break
    else:
        lines.append(prefix + value)
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return env_path


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - http.server API
        parsed = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(parsed.query)
        if "code" in query:
            _code["value"] = query["code"][0]
            body = b"<p>Done. Return to your terminal.</p>"
        else:
            error = query.get("error", ["unknown error"])[0]
            body = f"<p>Google said: {error}</p>".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # keep the console clean
        return


def _post_form(url: str, fields: dict[str, str]) -> dict:
    data = urllib.parse.urlencode(fields).encode()
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode())


def _post_json(url: str, payload: dict, token: str) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode())


def _send_test(token: str, sender: str, recipient: str) -> str:
    message = EmailMessage()
    message["To"] = recipient
    message["From"] = sender
    message["Subject"] = "ATLAS PPC mail test"
    message.set_content("This test came from the ATLAS PPC API. Mail works.")
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
    result = _post_json(SEND_URL, {"raw": raw}, token)
    return str(result.get("id") or "")


def main() -> int:
    parser = argparse.ArgumentParser(description="Get a Gmail refresh token.")
    parser.add_argument("--client-id", default=os.getenv("GMAIL_CLIENT_ID", ""))
    parser.add_argument("--client-secret", default=os.getenv("GMAIL_CLIENT_SECRET", ""))
    parser.add_argument("--sender", default="supportatlasppc@gmail.com")
    parser.add_argument("--to", default="", help="Send one test email to this address.")
    args = parser.parse_args()

    if not args.client_id or not args.client_secret:
        print("Missing --client-id or --client-secret. See the top of this file.")
        return 2

    query = urllib.parse.urlencode(
        {
            "client_id": args.client_id,
            "redirect_uri": REDIRECT,
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "login_hint": args.sender,
        }
    )
    url = f"{AUTH_URL}?{query}"
    print("\nOpen this page and sign in as", args.sender, "\n")
    print(url, "\n")
    webbrowser.open(url)

    server = HTTPServer(("127.0.0.1", PORT), _Handler)
    server.timeout = 300
    while not _code["value"]:
        server.handle_request()
    server.server_close()

    tokens = _post_form(
        TOKEN_URL,
        {
            "code": _code["value"],
            "client_id": args.client_id,
            "client_secret": args.client_secret,
            "redirect_uri": REDIRECT,
            "grant_type": "authorization_code",
        },
    )
    refresh = tokens.get("refresh_token", "")
    if not refresh:
        print("Google returned no refresh token. Remove this app from")
        print("https://myaccount.google.com/permissions and run again.")
        return 1

    env_path = save_to_env("GMAIL_CLIENT_ID", args.client_id)
    save_to_env("GMAIL_CLIENT_SECRET", args.client_secret)
    save_to_env("GMAIL_REFRESH_TOKEN", refresh)
    print("\nSaved GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET and")
    print("GMAIL_REFRESH_TOKEN in:", env_path)
    print("Git does not upload this file. You do not need to copy them.")
    print("Next run: scripts\\set-gmail-secrets.ps1")

    if args.to:
        message_id = _send_test(str(tokens.get("access_token", "")), args.sender, args.to)
        print("Test email sent to", args.to, "id:", message_id or "unknown")
    return 0


if __name__ == "__main__":
    sys.exit(main())
