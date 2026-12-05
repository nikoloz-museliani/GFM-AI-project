param(
  [string]$ApiBaseUrl = 'http://127.0.0.1:8000',
  [string]$UserId = 'usr_nino'
)

$ErrorActionPreference = 'Stop'
$headers = @{ 'X-User-Id' = $UserId }
$response = Invoke-RestMethod -Method Post -Uri "$($ApiBaseUrl.TrimEnd('/'))/api/demo/reset" -Headers $headers
$response | ConvertTo-Json -Depth 8
