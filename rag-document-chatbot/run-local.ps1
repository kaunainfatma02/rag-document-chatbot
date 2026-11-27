# DocuMind AI - one-click local setup + run (Windows PowerShell)
# Usage (from the project root, in VS Code terminal):
#   powershell -ExecutionPolicy Bypass -File .\run-local.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

function Need($cmd, $hint) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
        Write-Host "ERROR: '$cmd' not found. $hint" -ForegroundColor Red
        exit 1
    }
}

Write-Host "`n== Checking tools ==" -ForegroundColor Cyan
Need python "Install Python 3.12 from python.org (tick 'Add Python to PATH'), then restart VS Code."
Need node   "Install Node.js LTS from nodejs.org, then restart VS Code."
python --version
node --version

# ---------------- Backend ----------------
Write-Host "`n== Backend setup ==" -ForegroundColor Cyan
Set-Location "$root\backend"
if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment..."
    python -m venv .venv
}
$py = "$root\backend\.venv\Scripts\python.exe"
Write-Host "Installing Python packages (first run takes a few minutes)..."
& $py -m pip install --upgrade pip --quiet
& $py -m pip install -r requirements-dev.txt --quiet
if ($LASTEXITCODE -ne 0) { Write-Host "pip install failed. Use Python 3.11 or 3.12." -ForegroundColor Red; exit 1 }

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "`nCreated backend\.env - fill in DATABASE_URL, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, OPENAI_API_KEY." -ForegroundColor Yellow
    Start-Process notepad ".env" -Wait
}
$envText = Get-Content ".env" -Raw
if ($envText -match "<project-ref>|<db-password>|<service-role|OPENAI_API_KEY=sk-\.\.\.") {
    Write-Host "`nbackend\.env still has placeholder values. Opening it - fill them in, save, close Notepad." -ForegroundColor Yellow
    Start-Process notepad ".env" -Wait
}

# ---------------- Frontend ----------------
Write-Host "`n== Frontend setup ==" -ForegroundColor Cyan
Set-Location "$root\frontend"
if (-not (Test-Path "node_modules")) {
    Write-Host "Installing npm packages (first run takes a few minutes)..."
    npm install
    if ($LASTEXITCODE -ne 0) { Write-Host "npm install failed." -ForegroundColor Red; exit 1 }
}
if (-not (Test-Path ".env.local")) {
    Copy-Item ".env.example" ".env.local"
}

# ---------------- Start both ----------------
Write-Host "`n== Starting servers in two new windows ==" -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root\backend'; Write-Host 'BACKEND  http://localhost:8000  (Ctrl+C to stop)' -ForegroundColor Green; & '$py' -m uvicorn app.main:app --reload --port 8000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root\frontend'; Write-Host 'FRONTEND http://localhost:3000  (Ctrl+C to stop)' -ForegroundColor Green; npm run dev"

Write-Host "Waiting for servers to start..."
Start-Sleep -Seconds 12
try {
    $h = Invoke-RestMethod "http://localhost:8000/api/health" -TimeoutSec 10
    Write-Host "`nBackend health: $($h.status)" -ForegroundColor Green
    $h.checks | Format-List
    if ($h.status -ne "ok") { Write-Host "Anything not 'ok'/'configured' above = fix that value in backend\.env, then rerun." -ForegroundColor Yellow }
} catch {
    Write-Host "Backend not answering yet - check the BACKEND window for errors." -ForegroundColor Yellow
}
Start-Process "http://localhost:3000"
Write-Host "`nOpened http://localhost:3000 . Done." -ForegroundColor Green
Set-Location $root
