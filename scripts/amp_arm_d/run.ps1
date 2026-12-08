<#
.SYNOPSIS
    Self-contained Windows 11 PowerShell runner for Arm D's Postgres side against Meko Cloud AMP Postgres.

.DESCRIPTION
    Creates an isolated Python venv with pure-Python pg8000 (verified via SHA-256 hashes,
    no C compiler required), runs Arm D's batched Postgres workload for the sealed seeds
    (default 101..130), drops all temporary tables in a finally block, deletes local dsn.json
    in a finally block if used, and writes a scrubbed JSON report containing no host/user/password.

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
    [string]$SslMode = "require"
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Resolve-Path (Join-Path $ScriptDir "..\..")
$VenvDir = Join-Path $ScriptDir ".venv-amp"
$ReqFile = Join-Path $ScriptDir "requirements.txt"
$RunnerPy = Join-Path $ScriptDir "amp_runner.py"

# Locate Python 3 on Windows 11
$PythonCmd = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    $PythonCmd = @("py", "-3")
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $PythonCmd = @("python")
} else {
    throw "Python 3 was not found on PATH. Install Python 3.10 to 3.13 for Windows x64."
}

if (-not (Test-Path $VenvDir)) {
    Write-Host "Creating isolated venv at $VenvDir ..."
    if ($PythonCmd.Length -eq 2) {
        & $PythonCmd[0] $PythonCmd[1] -m venv $VenvDir
    } else {
        & $PythonCmd[0] -m venv $VenvDir
    }
    if ($LASTEXITCODE -ne 0) { throw "Failed to create Python venv." }
}

$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$VenvPip = Join-Path $VenvDir "Scripts\pip.exe"

Write-Host "Installing pure-Python pg8000 stack with --require-hashes ..."
& $VenvPip install --quiet --require-hashes --only-binary=:all: -r $ReqFile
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
