Param(
  [string[]]$CriticalPaths = @('backend/', 'frontend/', 'database/', 'lp/', 'codes/'),
  [string[]]$IgnorePrefixes = @('paper/', '.azure/', '.git/', '.vscode/')
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Is-InCriticalPath([string]$path) {
  foreach ($prefix in $CriticalPaths) {
    if ($path.StartsWith($prefix)) { return $true }
  }
  return $false
}

function Is-IgnoredPrefix([string]$path) {
  foreach ($prefix in $IgnorePrefixes) {
    if ($path.StartsWith($prefix)) { return $true }
  }
  return $false
}

function Is-IgnoredFile([string]$path) {
  # Ignore common generated artifacts that should never block a push.
  if ($path -match '(^|/)(__pycache__)(/|$)') { return $true }
  if ($path.EndsWith('.pyc')) { return $true }
  return $false
}

$lines = git status --porcelain=v1
if (-not $lines) {
  Write-Host 'OK: git working tree clean.'
  exit 0
}

$problems = New-Object System.Collections.Generic.List[string]

foreach ($line in $lines) {
  if ($line.Length -lt 4) { continue }

  # Format: XY<space>path  OR  ??<space>path
  $xy = $line.Substring(0, 2)
  $path = $line.Substring(3)

  # Normalize to forward slashes for prefix checks
  $path = $path -replace '\\', '/'

  if (Is-IgnoredPrefix $path) { continue }
  if (Is-IgnoredFile $path) { continue }
  if (-not (Is-InCriticalPath $path)) { continue }

  # Flag deletes or untracked in critical paths
  if ($xy -match 'D' -or $xy -eq '??') {
    $problems.Add($line)
  }
}

if ($problems.Count -gt 0) {
  Write-Host 'FAIL: Potential missing/deleted important files detected (critical paths):' -ForegroundColor Red
  $problems | ForEach-Object { Write-Host "  $_" -ForegroundColor Red }
  Write-Host ''
  Write-Host "Fix suggestions:" -ForegroundColor Yellow
  Write-Host "  - If files are new: run 'git add -A'" -ForegroundColor Yellow
  Write-Host "  - If files are deleted by mistake: run 'git restore -- <path>'" -ForegroundColor Yellow
  Write-Host "  - Re-run: .\\scripts\\git_preflight.ps1" -ForegroundColor Yellow
  exit 1
}

Write-Host 'OK: No untracked/deleted files in critical paths.'
exit 0
