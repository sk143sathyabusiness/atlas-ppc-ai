# Fix GitHub Actions Workflow YAML Parsing Error

## Problem
The `.github/workflows/keep-warm.yml` fails YAML parsing with "Invalid workflow file: line 36". The `run: |` block scalar containing `python3 -c "..."` with multiline Python code causes YAML parser confusion due to nested quotes and newlines.

## Root Cause
- YAML block scalar (`|`) preserves literal newlines
- `python3 -c "` opens a double-quoted shell string spanning multiple lines
- The YAML parser struggles with the multiline double-quoted string inside the block scalar
- Results in 0 jobs created (parse failure before execution)

## Solution
Rewrite the "Send alert email if down" step to:
1. Write Python script to a temp file using a shell heredoc (inside the `run: |` block)
2. Execute the temp file with `python3`

This avoids all nested quoting issues.

## Implementation

Replace the "Send alert email if down" step (lines 24-69) with:

```yaml
      - name: Send alert email if down
        if: steps.ping.outputs.DOWN == '1'
        env:
          SMTP_HOST: ${{ secrets.SMTP_HOST }}
          SMTP_PORT: ${{ secrets.SMTP_PORT }}
          SMTP_USER: ${{ secrets.SMTP_USER }}
          SMTP_PASSWORD: ${{ secrets.SMTP_PASSWORD }}
          SMTP_FROM: ${{ secrets.SMTP_FROM }}
          ALERT_TO: ${{ secrets.ALERT_EMAIL }}
          PING_STATUS: ${{ steps.ping.outputs.status }}
        run: |
          cat > /tmp/send_alert.py << 'PYEOF'
import os, smtplib, ssl, datetime
from email.message import EmailMessage

host = os.getenv('SMTP_HOST')
port = int(os.getenv('SMTP_PORT', '587'))
user = os.getenv('SMTP_USER')
pwd = os.getenv('SMTP_PASSWORD')
from_addr = os.getenv('SMTP_FROM', user)
to_addr = os.getenv('ALERT_TO')

if not all([host, user, pwd, to_addr]):
    print('Missing SMTP secrets, skipping email')
    exit(0)

msg = EmailMessage()
msg['Subject'] = 'ALERT: ATLAS PPC AI API - Render Service DOWN'
msg['From'] = from_addr
msg['To'] = to_addr
msg.set_content(
    'The Render free-tier service (atlas-ppc-ai-api) failed its health check.\n\n'
    f'Endpoint: https://api.atlasppcworkflow.dpdns.org/api/health\n'
    f'Response code: {os.getenv("PING_STATUS", "timeout")}\n'
    f'Time: {datetime.datetime.utcnow().isoformat()}Z\n\n'
    'This is likely due to the free instance spinning down after inactivity.\n'
    'The GitHub Actions workflow will continue pinging every 5 minutes to warm it up.'
)

context = ssl.create_default_context()
with smtplib.SMTP(host, port) as server:
    server.starttls(context=context)
    server.login(user, pwd)
    server.send_message(msg)
print('Alert email sent to', to_addr)
PYEOF
          python3 /tmp/send_alert.py
```

Key points:
- Heredoc delimiter `'PYEOF'` (single-quoted) prevents shell interpolation
- Python script uses f-strings freely (no shell quoting conflicts)
- Script written to `/tmp/send_alert.py` then executed
- All indentation inside `run: |` block is preserved literally

## Validation
1. Push the fixed workflow
2. Check Actions tab - should show jobs running (not "workflow graph cannot be shown")
3. Verify scheduled runs trigger every 5 minutes
4. Test manual dispatch works