$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$failed = @()

Write-Output "[1/3] ruff"
python -m ruff check src/fintech_core tests/test_fintech_core.py
if ($LASTEXITCODE -ne 0) { $failed += "ruff" }

Write-Output "[2/3] mypy"
python -m mypy
if ($LASTEXITCODE -ne 0) { $failed += "mypy" }

Write-Output "[3/3] pytest"
python -m pytest tests/test_fintech_core.py -q
if ($LASTEXITCODE -ne 0) { $failed += "pytest" }

if ($failed.Count -gt 0) {
    Write-Output ""
    Write-Output ("FAILED: " + ($failed -join ", "))
    exit 1
}

Write-Output ""
Write-Output "GATE GREEN: ruff, mypy, pytest"
exit 0
