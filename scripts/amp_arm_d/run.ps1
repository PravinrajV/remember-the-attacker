<#
.SYNOPSIS
    Self-contained Windows 11 PowerShell runner for the SQL entity-store half of Arm D
    against Meko Cloud AMP Postgres (PostgreSQL 18.2).

.DESCRIPTION
    Executes ONLY the SQL entity-store half of Arm D (no Meko behavioral memory),
    measuring AMP Postgres connectivity, latency, query counts, and SQLite parity.
    Selects the matching per-Python SHA-256 hashed requirements file (Python 3.10 to 3.13,
    using pure-Python pg8000 1.31.2 with zero C compiler required), verifies Python version
    BEFORE touching dsn.json, drops created tables in finally, and deletes local dsn.json
    in finally if used.

.EXAMPLE
    # 1. Dry run (counts exact planned SQL queries, sends nothing over network):
    .\scripts\amp_arm_d\run.ps1 -DryRun

.EXAMPLE
    # 2. Live run using RTA_AMP_DSN environment variable (full sealed seeds 101..130):
    $env:RTA_AMP_DSN = "postgresql://..."
    .\scripts\amp_arm_d\run.ps1 -Seeds 101..130

.EXAMPLE
    # 3. Live run using local git-ignored scripts\amp_arm_d\dsn.json (auto-deleted in finally):
    .\scripts\amp_arm_d\run.ps1 -Seeds 101..130 -DsnFile .\scripts\amp_arm_d\dsn.json
#>

param(
    [switch]$DryRun,
    [string]$Seeds = "101..130",
    [string]$DsnFile = "",
    [string]$Out = "results\amp_arm_d_results.json",
    [string]$SslMode = "require",
    [string]$PythonExe = "",
    [string]$WheelDir = ""
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Resolve-Path (Join-Path $ScriptDir "..\..")
$VenvDir = Join-Path $ScriptDir ".venv-amp"
$RunnerPy = Join-Path $ScriptDir "amp_runner.py"

# Locate Python 3.10 to 3.13 BEFORE touching dsn.json (prefer explicit 3.12/3.13/3.11/3.10 over py -3)
$PythonCmd = $null
if ($PythonExe -ne "") {
    $PythonCmd = @($PythonExe)
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    foreach ($ver in @("-3.12", "-3.13", "-3.11", "-3.10")) {
        & py $ver -c "import sys" 2>$null
        if ($LASTEXITCODE -eq 0) {
            $PythonCmd = @("py", $ver)
            break
        }
    }
}
if ($null -eq $PythonCmd -and (Get-Command python -ErrorAction SilentlyContinue)) {
    $PythonCmd = @("python")
}
if ($null -eq $PythonCmd) {
    throw "Python 3.10 to 3.13 was not found on PATH. dsn.json was not touched."
}

if ($PythonCmd.Length -eq 2) {
    $PyTag = (& $PythonCmd[0] $PythonCmd[1] -c "import sys; print(f'py{sys.version_info[0]}{sys.version_info[1]}')" ).Trim()
} else {
    $PyTag = (& $PythonCmd[0] -c "import sys; print(f'py{sys.version_info[0]}{sys.version_info[1]}')" ).Trim()
}

$ReqFile = Join-Path $ScriptDir "requirements\$PyTag.txt"
if (-not (Test-Path $ReqFile)) {
    throw "Unsupported Python version ($PyTag). Supported: Python 3.10 to 3.13 (x64). dsn.json was not touched."
}

if (-not (Test-Path $VenvDir)) {
    Write-Host "Creating isolated venv at $VenvDir ($PyTag) ..."
    if ($PythonCmd.Length -eq 2) {
        & $PythonCmd[0] $PythonCmd[1] -m venv $VenvDir
    } else {
        & $PythonCmd[0] -m venv $VenvDir
    }
    if ($LASTEXITCODE -ne 0) { throw "Failed to create Python venv." }
}

$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$VenvPip = Join-Path $VenvDir "Scripts\pip.exe"

if ($WheelDir -ne "") {
    Write-Host "Installing pure-Python pg8000 1.31.2 stack ($PyTag) OFFLINE from $WheelDir with --require-hashes ..."
    & $VenvPip install --quiet --no-index --find-links $WheelDir --require-hashes --only-binary=:all: -r $ReqFile
} else {
    Write-Host "Installing pure-Python pg8000 1.31.2 stack ($PyTag) with --require-hashes ..."
    & $VenvPip install --quiet --require-hashes --only-binary=:all: -r $ReqFile
}
if ($LASTEXITCODE -ne 0) { throw "pip install --require-hashes failed." }

$ArgsList = @(
    $RunnerPy,
    "--seeds", $Seeds,
    "--out", (Join-Path $RepoRoot $Out),
    "--sslmode", $SslMode
)
if ($DryRun) {
    $ArgsList += "--dry-run"
}
if ($DsnFile -ne "") {
    $ArgsList += @("--dsn-file", $DsnFile)
}

Push-Location $RepoRoot
try {
    & $VenvPython @ArgsList
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
