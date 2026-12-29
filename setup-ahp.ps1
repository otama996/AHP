param([switch]$Offline,[switch]$Browser)
$ErrorActionPreference = 'Stop'
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw 'Install uv first.' }
if ($Browser) {
    foreach ($tool in 'node','npm.cmd') {
        if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
            throw "Missing $tool. Install Node.js 24 with npm for the optional browser UI."
        }
    }
    $nodeMajor = node -p 'parseInt(process.versions.node,10)'
    if ($LASTEXITCODE -or [int]$nodeMajor -lt 24) { throw 'Use Node.js 24 or later.' }
}
$options = @()
if ($Offline) { $options = @('--offline') }
Push-Location -LiteralPath "$PSScriptRoot\backend"
try {
    uv sync --locked --python 3.13 @options
    if ($LASTEXITCODE) { throw 'Backend installation failed.' }
    if (Test-Path -LiteralPath "$PSScriptRoot\.codex\config.toml") {
        & "$PSScriptRoot\backend\.venv\Scripts\python.exe" -E -s register_coach.py --refresh-project
        if ($LASTEXITCODE) { Write-Warning 'Check the paths in your project Codex configuration.' }
    }
    if ($Browser) {
        Set-Location -LiteralPath "$PSScriptRoot\extension"
        npm.cmd ci --no-audit --no-fund @options
        if ($LASTEXITCODE) { throw 'Extension installation failed.' }
        npm.cmd run build
        if ($LASTEXITCODE) { throw 'Extension build failed.' }
    }
} finally { Pop-Location }
Write-Output 'Codex reports ready. Try .\open-ahp.ps1 -Demo or ask $ahp-report for a weekly report in this project.'
if ($Browser) { Write-Output 'Optional browser UI ready. Run .\open-ahp.ps1 -Browser and load extension\dist in Edge developer mode.' }
