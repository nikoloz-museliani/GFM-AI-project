$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$frontend = Join-Path $repoRoot 'frontend'

Push-Location $frontend
try {
  $env:BACKEND_URL = 'http://127.0.0.1:8000'
  npm.cmd run dev
} finally {
  Pop-Location
}
