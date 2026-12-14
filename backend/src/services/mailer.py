"""Outbound email with a safe no-op fallback.

SMTP_* settings come from the environment. When SMTP_HOST is empty the send
is recorded as "skipped" so callers can still show the link or text for
manual sending — the workflow never hard-fails on missing mail config.
"""

import base64
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from .. import settings, supabase


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# Access tokens last an hour; a Worker isolate may send several emails.
_gmail_token: dict[str, Any] = {"value": "", "expires": 0.0}


def gmail_configured() -> bool:
    return bool(
        settings.GMAIL_CLIENT_ID
        and settings.GMAIL_CLIENT_SECRET
        and settings.GMAIL_REFRESH_TOKEN
    )


def smtp_configured() -> bool:
    """True only when a send could succeed.

    An HTTP mail API without a key would fail with 401, so it does not count
    as configured. That keeps the Overview banner honest.
    """
    if gmail_configured():
        return True
    if settings.MAIL_API_URL:
        return bool(settings.MAIL_API_KEY)
    # Raw SMTP needs a socket, which a Cloudflare Worker does not have.
    return bool(settings.SMTP_HOST) and bool(settings.SMTP_PASSWORD)


def _gmail_access_token() -> str:
    """Exchange the refresh token for a short-lived access token."""
    if _gmail_token["value"] and _gmail_token["expires"] > time.time() + 60:
        return str(_gmail_token["value"])
    response = httpx.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": settings.GMAIL_CLIENT_ID,
            "client_secret": settings.GMAIL_CLIENT_SECRET,
            "refresh_token": settings.GMAIL_REFRESH_TOKEN,
            "grant_type": "refresh_token",
        },
        timeout=15.0,
    )
    if response.status_code != 200:
        raise RuntimeError(f"gmail token {response.status_code}: {response.text[:300]}")
    payload = response.json()
    _gmail_token["value"] = str(payload.get("access_token") or "")
    _gmail_token["expires"] = time.time() + int(payload.get("expires_in") or 3000)
    if not _gmail_token["value"]:
        raise RuntimeError("gmail token response had no access_token")
    return str(_gmail_token["value"])


def _send_gmail(
    recipient: str,
    subject: str,
    body: str,
    cc: list[str] | None = None,
) -> None:
    """Send through the Gmail API (HTTPS only, no socket)."""
    from email.message import EmailMessage

    message = EmailMessage()
    message["To"] = recipient
    message["From"] = settings.SMTP_FROM
    message["Subject"] = subject
    cc_list = [_safe_header(addr, 320) for addr in (cc or []) if addr.strip()]
    if cc_list:
        message["Cc"] = ", ".join(cc_list)
    message.set_content(body)
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
    response = httpx.post(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
        headers={
            "Authorization": f"Bearer {_gmail_access_token()}",
            "Content-Type": "application/json",
        },
        json={"raw": raw},
        timeout=20.0,
    )
    if response.status_code >= 400:
        raise RuntimeError(f"gmail api {response.status_code}: {response.text[:300]}")


def _send_http(recipient: str, subject: str, body: str) -> None:
    """HTTP mail API (Resend-compatible). Works in Cloudflare Workers."""
    headers = {"Content-Type": "application/json"}
    if settings.MAIL_API_KEY:
        headers["Authorization"] = f"Bearer {settings.MAIL_API_KEY}"
    response = httpx.post(
        settings.MAIL_API_URL,
        json={
            "from": settings.SMTP_FROM,
            "to": [recipient],
            "subject": subject,
            "text": body,
        },
        headers=headers,
        timeout=15.0,
    )
    if response.status_code >= 400:
        raise RuntimeError(f"mail API {response.status_code}: {response.text[:300]}")


def _send_smtp(recipient: str, subject: str, body: str, cc: list[str] | None = None) -> None:
    # Imported lazily: Cloudflare Workers have no SMTP sockets, and these
    # stdlib modules may be unavailable there.
    import smtplib
    from email.mime.text import MIMEText

    cc_list = [_safe_header(addr, 320) for addr in (cc or []) if addr.strip()]
    message = MIMEText(body, "plain", "utf-8")
    message["Subject"] = subject
    message["From"] = settings.SMTP_FROM
    message["To"] = recipient
    if cc_list:
        message["Cc"] = ", ".join(cc_list)
    all_recipients = [recipient, *cc_list]
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
        if settings.SMTP_STARTTLS:
            server.starttls()
        if settings.SMTP_USER:
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.sendmail(settings.SMTP_FROM, all_recipients, message.as_string())


def _safe_header(value: str, limit: int = 200) -> str:
    """Strip CR/LF so subject/recipient can never inject extra headers."""
    cleaned = " ".join(str(value).split())
    return cleaned[:limit]


def send_email(
    recipient: str,
    subject: str,
    body: str,
    *,
    query_id: str | None = None,
    cc: list[str] | None = None,
) -> dict[str, Any]:
    """Send one email and log the attempt in notifications."""
    recipient = _safe_header(recipient, 320)
    subject = _safe_header(subject)
    record: dict[str, Any] = {
        "query_id": query_id,
        "channel": "email",
        "recipient": recipient,
        "subject": subject,
        "body": body,
    }
    if not smtp_configured():
        record.update({"status": "skipped", "error": "SMTP not configured", "created_at": _now()})
        _log(record)
        return {"status": "skipped", "recipient": recipient}
    try:
        if gmail_configured():
            _send_gmail(recipient, subject, body, cc=cc)
        elif settings.MAIL_API_URL:
            _send_http(recipient, subject, body)
            for addr in cc or []:
                if addr.strip() and addr.strip().lower() != recipient.lower():
                    _send_http(_safe_header(addr, 320), subject, body)
        else:
            _send_smtp(recipient, subject, body, cc=cc)
        record.update({"status": "sent", "sent_at": _now(), "created_at": _now()})
        _log(record)
        return {"status": "sent", "recipient": recipient}
    except Exception as error:  # noqa: BLE001 - mail failures must not break the workflow
        record.update({"status": "failed", "error": str(error)[:500], "created_at": _now()})
        _log(record)
        return {"status": "failed", "recipient": recipient, "error": str(error)[:500]}


def _log(record: dict[str, Any]) -> None:
    try:
        supabase.insert("notifications", record)
    except Exception:
        # Notification logging is best-effort; never block the caller.
        pass


def send_many(recipients: list[str], subject: str, body: str, *, query_id: str | None = None) -> list[dict[str, Any]]:
    return [send_email(email.strip(), subject, body, query_id=query_id)
            for email in recipients if email.strip()]
