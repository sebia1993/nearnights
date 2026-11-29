param(
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{40}$')][string]$SourceSha,
    [Parameter(Mandatory=$true)][string]$OutputParent,
    [string]$PythonExe = 'python'
)
$ErrorActionPreference = 'Stop'
# Explicit app-only build. No installation, downloads, publishing, or engine launch.
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    & $PythonExe -m studio.local_ai.qa_build --source-sha $SourceSha --output-parent $OutputParent
    if ($LASTEXITCODE -ne 0) { throw "Local AI QA build failed: $LASTEXITCODE" }
}
finally {
    Pop-Location
}
