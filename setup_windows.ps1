#requires -Version 5.1
# Bootstrap the Academic Scheduling System on Windows.
#
# What it does:
#   Creates a local Python virtual environment (.venv)
#   Installs backend dependencies (pip install -r backend/requirements.txt)
#   Copies example env files if missing (backend/.env, frontend/.env)
#   Installs frontend dependencies (npm install) if Node.js is available
#   Optionally applies MySQL schema and seeds sample data
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1
#
# With schema + seed:
#   powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1 -ApplySchema -Seed

[CmdletBinding()]
param(
  [switch]$ApplySchema,
  [switch]$Seed,
  [switch]$SkipFrontend,
  [switch]$SkipBackend,
  [bool]$UseConda = $true,
  [string]$CondaEnvName = 'sp-research'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Write-Step([string]$Message) {
  Write-Host "`n==> $Message" -ForegroundColor Cyan
}

function Write-Warn([string]$Message) {
  Write-Host "WARNING: $Message" -ForegroundColor Yellow
}

function Write-Ok([string]$Message) {
  Write-Host "[OK] $Message" -ForegroundColor Green
}

function Get-RepoRoot {
  $here = (Get-Location).Path
  if ((Test-Path (Join-Path $here 'backend')) -and (Test-Path (Join-Path $here 'frontend'))) {
    return $here
  }

  $p = Get-Item $here
  for ($i = 0; $i -lt 6; $i++) {
    $parent = $p.Parent
    if (-not $parent) { break }
    if ((Test-Path (Join-Path $parent.FullName 'backend')) -and (Test-Path (Join-Path $parent.FullName 'frontend'))) {
      return $parent.FullName
    }
    $p = $parent
  }

  throw "Run this script from the repo root (folder containing 'backend' and 'frontend')."
}

function Initialize-EnvFile([string]$TargetPath, [string]$ExamplePath) {
  if (Test-Path $TargetPath) {
    Write-Ok "Env file exists: $TargetPath"
    return
  }
  if (-not (Test-Path $ExamplePath)) {
    Write-Warn "Missing example env file: $ExamplePath (skipping)"
    return
  }

  Copy-Item -Path $ExamplePath -Destination $TargetPath
  Write-Ok "Created env file: $TargetPath"
}

function Initialize-Venv([string]$RepoRoot) {
  $venvPy = Join-Path $RepoRoot '.venv\Scripts\python.exe'
  if (Test-Path $venvPy) {
    Write-Ok "Python venv already exists (.venv)"
    return $venvPy
  }

  Write-Step "Creating Python virtual environment (.venv)"

  $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
  $pythonCmd = Get-Command python -ErrorAction SilentlyContinue

  if ($pyLauncher) {
    & py -m venv (Join-Path $RepoRoot '.venv')
  }
  elseif ($pythonCmd) {
    & python -m venv (Join-Path $RepoRoot '.venv')
  }
  else {
    throw "Python is not installed or not on PATH. Install Python 3.10+ and re-run."
  }

  if (-not (Test-Path $venvPy)) {
    throw "Failed to create venv at $venvPy"
  }

  Write-Ok "Created Python venv: $venvPy"
  return $venvPy
}

function Get-CondaRunner([string]$EnvName) {
  $condaCmd = Get-Command conda -ErrorAction SilentlyContinue
  if (-not $condaCmd) {
    return $null
  }
  return @('conda', 'run', '-n', $EnvName)
}

function Get-DotEnvMap([string]$EnvPath) {
  $map = @{}
  if (-not (Test-Path $EnvPath)) { return $map }

  foreach ($line in (Get-Content $EnvPath)) {
    $t = $line.Trim()
    if (-not $t) { continue }
    if ($t.StartsWith('#')) { continue }

    $idx = $t.IndexOf('=')
    if ($idx -lt 1) { continue }

    $key = $t.Substring(0, $idx).Trim()
    $val = $t.Substring($idx + 1).Trim()

    if (($val.StartsWith('"') -and $val.EndsWith('"')) -or ($val.StartsWith("'") -and $val.EndsWith("'"))) {
      $val = $val.Substring(1, $val.Length - 2)
    }

    $map[$key] = $val
  }

  return $map
}

$repoRoot = Get-RepoRoot
Push-Location $repoRoot

try {
  Write-Step "Initializing .env files"
  Initialize-EnvFile (Join-Path $repoRoot 'backend\.env') (Join-Path $repoRoot 'backend\.env.example')
  Initialize-EnvFile (Join-Path $repoRoot 'frontend\.env') (Join-Path $repoRoot 'frontend\.env.example')

  if (-not $SkipBackend) {
    $condaRunner = $null
    if ($UseConda) {
      $condaRunner = Get-CondaRunner -EnvName $CondaEnvName
      if (-not $condaRunner) {
        Write-Warn "Conda not found on PATH; falling back to .venv."
      }
    }

    if ($condaRunner) {
      Write-Step "Installing backend dependencies (Conda env: $CondaEnvName)"
      & $condaRunner python -m pip install --upgrade pip
      & $condaRunner python -m pip install -r (Join-Path $repoRoot 'backend\requirements.txt')
      Write-Ok "Backend dependencies installed (Conda)"
    } else {
      $venvPy = Initialize-Venv $repoRoot

      Write-Step "Upgrading pip"
      & $venvPy -m pip install --upgrade pip

      Write-Step "Installing backend dependencies"
      & $venvPy -m pip install -r (Join-Path $repoRoot 'backend\requirements.txt')
      Write-Ok "Backend dependencies installed"
    }
  } else {
    Write-Warn "Skipping backend setup (SkipBackend)"
  }

  if (-not $SkipFrontend) {
    Write-Step "Checking Node.js / npm"
    $nodeCmd = Get-Command node -ErrorAction SilentlyContinue
    $npmCmd = Get-Command npm -ErrorAction SilentlyContinue

    if (-not $nodeCmd -or -not $npmCmd) {
      Write-Warn "Node.js/npm not found. Frontend deps will NOT be installed."
      Write-Host "Run: .\\install-nodejs.ps1 (or install from https://nodejs.org/) and then re-run this script." -ForegroundColor Yellow
    } else {
      Write-Ok ("Node: {0}" -f (& node --version))
      Write-Ok ("npm:  {0}" -f (& npm --version))

      Write-Step "Installing frontend dependencies (npm install)"
      Push-Location (Join-Path $repoRoot 'frontend')
      try {
        & npm install
        Write-Ok "Frontend dependencies installed"
      } finally {
        Pop-Location
      }
    }
  } else {
    Write-Warn "Skipping frontend setup (SkipFrontend)"
  }

  if ($ApplySchema) {
    Write-Step "Applying MySQL schema (requires mysql client + running MySQL service)"

    $mysqlCmd = Get-Command mysql -ErrorAction SilentlyContinue
    if (-not $mysqlCmd) {
      Write-Warn "mysql client not found on PATH. Install MySQL (or add mysql.exe to PATH) to use -ApplySchema."
    } else {
      $envMap = Get-DotEnvMap (Join-Path $repoRoot 'backend\.env')
      $dbUser = $envMap['DB_USER']
      $dbHost = $envMap['DB_HOST']
      $dbPort = $envMap['DB_PORT']

      if (-not $dbUser) { $dbUser = 'root' }
      if (-not $dbHost) { $dbHost = 'localhost' }
      if (-not $dbPort) { $dbPort = '3306' }

      $schemaPath = Join-Path $repoRoot 'database\schema.sql'
      if (-not (Test-Path $schemaPath)) {
        Write-Warn "schema.sql not found at $schemaPath"
      } else {
        Write-Host "You will be prompted for your MySQL password." -ForegroundColor Yellow
        Get-Content $schemaPath -Raw | & mysql -u $dbUser -h $dbHost -P $dbPort -p
        Write-Ok "Schema applied"
      }
    }
  }

  if ($Seed) {
    if ($SkipBackend) {
      Write-Warn "Cannot seed because backend setup was skipped."
    } else {
      $condaRunner = $null
      if ($UseConda) {
        $condaRunner = Get-CondaRunner -EnvName $CondaEnvName
      }

      Write-Step "Seeding database (final snapshot)"
      Push-Location (Join-Path $repoRoot 'backend')
      try {
        if ($condaRunner) {
          & $condaRunner python seed.py final --purge
        } else {
          $venvPy = Join-Path $repoRoot '.venv\Scripts\python.exe'
          if (-not (Test-Path $venvPy)) {
            throw "Missing venv python at $venvPy. Re-run without -SkipBackend or without -UseConda."
          }
          & $venvPy seed.py final --purge
        }
        Write-Ok "Database seeded"
      } finally {
        Pop-Location
      }
    }
  }

  Write-Step "Next steps"
  Write-Host "Backend:" -ForegroundColor Cyan
  Write-Host "  # From repo root (preferred)" -ForegroundColor Gray
  if ($UseConda) {
    $condaPython = $null
    if (-not [string]::IsNullOrWhiteSpace($env:CONDA_PREFIX)) {
      $candidate = Join-Path $env:CONDA_PREFIX 'python.exe'
      if (Test-Path $candidate) {
        $condaPython = $candidate
      }
    }
    if ($condaPython) {
      Write-Host "  $condaPython -m uvicorn app.main:app --app-dir .\\backend --host 127.0.0.1 --port 8000" -ForegroundColor Gray
    } else {
      Write-Host "  conda run -n $CondaEnvName python -m uvicorn app.main:app --app-dir .\\backend --host 127.0.0.1 --port 8000" -ForegroundColor Gray
    }
  } else {
    Write-Host "  .\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --app-dir .\\backend --host 127.0.0.1 --port 8000" -ForegroundColor Gray
  }
  Write-Host "Frontend:" -ForegroundColor Cyan
  Write-Host "  cd frontend" -ForegroundColor Gray
  Write-Host "  npm run dev" -ForegroundColor Gray
  Write-Host "Verify:" -ForegroundColor Cyan
  Write-Host "  http://localhost:8000/docs" -ForegroundColor Gray
  Write-Host "  http://localhost:5173" -ForegroundColor Gray

} finally {
  Pop-Location
}
