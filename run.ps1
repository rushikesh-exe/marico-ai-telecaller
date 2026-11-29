# One-command start (Windows PowerShell). Creates the venv on first run, then serves the call console.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) {
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install --quiet --upgrade pip
    .\.venv\Scripts\python.exe -m pip install --quiet -r requirements.txt
}
if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host "Created .env: add ANTHROPIC_API_KEY or run 'ant auth login'." }
Write-Host "Open http://127.0.0.1:8000 in Microsoft Edge or Chrome"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
