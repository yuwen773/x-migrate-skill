# Install the skill into %USERPROFILE%\.claude\skills\x-migrate
#
# The skill payload lives in skill\ so that this repository can carry a README
# and a license without them ending up inside the installed skill - an Agent
# reads everything in the skill directory, and a README there is just noise in
# its context window.
#
#   .\install.ps1
#   .\install.ps1 -Target "D:\somewhere\else"

param(
    [string]$Target = (Join-Path $HOME ".claude\skills\x-migrate")
)

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$source = Join-Path $here "skills\x-migrate"

if (-not (Test-Path $source)) {
    Write-Error "skill\ not found next to install.ps1"
    exit 1
}

$parent = Split-Path -Parent $Target
if (-not (Test-Path $parent)) {
    New-Item -ItemType Directory -Path $parent -Force | Out-Null
}

if (Test-Path $Target) {
    Write-Host "updating existing install at $Target"
    Get-ChildItem $source | ForEach-Object {
        $dest = Join-Path $Target $_.Name
        if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
        Copy-Item $_.FullName $dest -Recurse -Force
    }
} else {
    Copy-Item $source $Target -Recurse -Force
}

$cache = Join-Path $Target "scripts\__pycache__"
if (Test-Path $cache) { Remove-Item $cache -Recurse -Force }

Write-Host "installed to $Target"
Write-Host ""
Write-Host "next:"
Write-Host "  cd `"$Target`""
Write-Host "  node scripts\test-hook.mjs        # self-check"
Write-Host "  python scripts\xm.py profiles      # which Chrome profile is which account"
