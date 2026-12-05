$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $repoRoot 'backend'
$python = Join-Path (Split-Path -Parent $repoRoot) '.venv\Scripts\python.exe'

if (-not (Test-Path $python)) {
  throw "Python virtual environment not found at $python. Create it or update scripts/run-backend.ps1."
}

Push-Location $backend
try {
  $env:PYTHONIOENCODING = 'utf-8'
  & $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
} finally {
  Pop-Location
}
