param(
    [ValidateSet("S0", "S1", "S2", "S3", "S4", "S5")]
    [string]$Scenario = "S0",
    [switch]$SkipTests,
    [switch]$NoLaunch
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# Locate a working Python executable (prefer python3 over WindowsApps stub)
$PythonCmd = $null
foreach ($candidate in @("python3", "python", "py")) {
    $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
    if ($cmd) {
        try {
            & $candidate -c "import sys" 2>$null
            if ($LASTEXITCODE -eq 0) {
                $PythonCmd = $candidate
                break
            }
        } catch {
            continue
        }
    }
}

if (-not $PythonCmd) {
    Write-Error "No working Python interpreter found in PATH."
    exit 1
}

Write-Host "Using Python: $PythonCmd" -ForegroundColor Cyan

if (-not $SkipTests) {
    Write-Host "`nRunning project test suite..." -ForegroundColor Yellow
    & $PythonCmd -m pytest tests/ -v
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Tests failed (exit code $LASTEXITCODE). Aborting app launch."
        exit $LASTEXITCODE
    }
    Write-Host "All tests passed.`n" -ForegroundColor Green
}

if (-not $NoLaunch) {
    Write-Host "Launching Urban Visualization V1 (Scenario: $Scenario)..." -ForegroundColor Cyan
    & $PythonCmd run_urban_viz.py --scenario $Scenario
}
