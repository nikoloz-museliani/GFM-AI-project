param([switch]$BuildFrontend)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path (Split-Path -Parent $repoRoot) '.venv\Scripts\python.exe'

if (-not (Test-Path $python)) {
  throw "Python virtual environment not found at $python."
}

Push-Location (Join-Path $repoRoot 'backend')
try {
  & $python -m pytest tests -q
  if ($LASTEXITCODE -ne 0) { throw 'Backend tests failed.' }
} finally {
  Pop-Location
}

if ($BuildFrontend) {
  Push-Location (Join-Path $repoRoot 'frontend')
  try {
    npm.cmd run build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend production build failed.' }
  } finally {
    Pop-Location
  }
}
