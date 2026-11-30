# autonode one-command setup + run (Windows PowerShell 5.1+ / PowerShell 7)
#   .\run.ps1              set up (first run only) and start backend :8000 + frontend :3000
#   .\run.ps1 -SetupOnly   install dependencies, then exit
#   .\run.ps1 -Smoke       install dependencies, run tests/smoke_test.py, then exit
#   .\run.ps1 -BackendOnly start only the Jac API on :8000
param([switch]$SetupOnly, [switch]$Smoke, [switch]$BackendOnly)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"
$Venv = Join-Path $Backend ".venv"
$Py = Join-Path $Venv "Scripts\python.exe"
$Jac = Join-Path $Venv "Scripts\jac.exe"

function Need($cmd, $hint) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "Missing '$cmd'. $hint" }
}
Need python "Install Python 3.11+ from python.org"
$pyver = & python -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ([version]$pyver -lt [version]"3.11") { throw "Python 3.11+ required (found $pyver)" }

# --- backend: venv + pinned deps (jaclang==0.11.2) ---
if (-not (Test-Path $Jac)) {
    Write-Host "[setup] creating backend/.venv and installing backend/requirements.txt"
    & python -m venv $Venv
    & $Py -m pip install --disable-pip-version-check -q -r (Join-Path $Backend "requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
}

if ($Smoke) {
    & $Py (Join-Path $Root "tests\smoke_test.py")
    exit $LASTEXITCODE
}

# --- frontend: exact versions from package-lock.json ---
if (-not $BackendOnly) {
    Need npm "Install Node.js 18+ from nodejs.org"
    # Check the actual binary: a leftover node_modules folder (e.g. empty dirs
    # after node_modules was untracked) must not skip the install.
    if (-not (Test-Path (Join-Path $Frontend "node_modules\.bin\react-scripts.cmd"))) {
        Write-Host "[setup] npm ci (frontend, from package-lock.json)"
        Push-Location $Frontend; try { & npm ci --no-audit --no-fund --loglevel=error; if ($LASTEXITCODE -ne 0) { throw "npm ci failed" } } finally { Pop-Location }
    }
}
if ($SetupOnly) { Write-Host "[setup] done"; exit 0 }

# --- run ---
Write-Host "[run] backend  -> http://localhost:8000  (jac start server.jac)"
$be = Start-Process -FilePath $Jac -ArgumentList "start", "server.jac", "-p", "8000" -WorkingDirectory $Backend -PassThru -NoNewWindow
try {
    if ($BackendOnly) { Wait-Process -Id $be.Id; return }
    Write-Host "[run] frontend -> http://localhost:3000  (Ctrl+C stops both)"
    Push-Location $Frontend; try { & npm start } finally { Pop-Location }
} finally {
    if (-not $be.HasExited) { & taskkill /PID $be.Id /T /F | Out-Null }
}
