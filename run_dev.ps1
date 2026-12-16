# Local dev launcher for JEE Duels.
# Uses the app's built-in WAITLIST_BYPASS_KEY so you can log in / sign up while
# WAITLIST_MODE = True. The key lives in .dev_bypass_key (gitignored), never in
# the source, and is regenerated on a fresh checkout.
#
# Usage:  .\run_dev.ps1
# Then your browser opens http://127.0.0.1:5000/login?bypass=<key> once.
# That marks this browser session as bypassed until you log out.

param([switch]$NoBrowser)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

$keyFile = Join-Path $PSScriptRoot ".dev_bypass_key"
if (-not (Test-Path -LiteralPath $keyFile)) {
    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    $rng.Dispose()
    (($bytes | ForEach-Object { $_.ToString("x2") }) -join "") | Set-Content -LiteralPath $keyFile -NoNewline
    Write-Host "Generated a new dev bypass key in .dev_bypass_key"
}

$key = (Get-Content -LiteralPath $keyFile -Raw).Trim()
$env:WAITLIST_BYPASS_KEY = $key
$url = "http://127.0.0.1:5000/login?bypass=$key"

Write-Host "Bypass URL: $url"
Write-Host "Opening it in ~3s; server starts below. Ctrl+C to stop."

# Open the bypass link once the dev server has had time to bind :5000.
if (-not $NoBrowser) {
    Start-Job -ScriptBlock {
        param($u)
        Start-Sleep -Seconds 3
        Start-Process $u
    } -ArgumentList $url | Out-Null
}

python app.py
