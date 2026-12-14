# Set the three Gmail Worker secrets (masked input), deploy, and check mail.
# Run from the backend folder:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\set-gmail-secrets.ps1
# Values read from backend/.env first if present; else it asks you (hidden).
# Values are never printed and never written to a file. Do not paste them in chat.

$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

function Get-EnvValue([string]$Name) {
    $line = Get-Content ".env" -ErrorAction SilentlyContinue |
        Where-Object { $_ -match "^$Name=" } | Select-Object -First 1
    if ($line) { return ($line -split "=", 2)[1].Trim().Trim('"').Trim("'") }
    return ""
}

function Get-SecretValue([string]$Name) {
    $existing = Get-EnvValue $Name
    if ($existing) { return $existing }
    $secure = Read-Host "Paste $Name (hidden, then Enter)" -AsSecureString
    $plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
    if (-not $plain) { throw "$Name is empty. Stop." }
    return $plain
}

foreach ($name in "GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET", "GMAIL_REFRESH_TOKEN") {
    $value = Get-SecretValue $name
    Write-Host "Setting $name ..."
    # Wrangler reads the value from stdin when piped. It does not print it.
    $value | npx wrangler secret put $name
    if ($LASTEXITCODE -ne 0) { throw "Failed to set $name." }
}

Write-Host "Deploying Worker ..."
npx wrangler deploy
if ($LASTEXITCODE -ne 0) { throw "Deploy failed." }

Write-Host "Checking live mail ..."
Start-Sleep -Seconds 5
$result = Invoke-RestMethod "https://api.atlasppcworkflow.dpdns.org/api/health/mail"
$result | ConvertTo-Json -Compress
if ($result.via -eq "gmail_api" -and $result.smtp_configured) {
    Write-Host "OK: live mail is on (via gmail_api)."
} else {
    Write-Host "Not on yet. Wait 30 seconds and open:"
    Write-Host "https://api.atlasppcworkflow.dpdns.org/api/health/mail"
}
