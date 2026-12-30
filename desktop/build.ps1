[CmdletBinding()]
param([switch]$ReuseNodeModules, [switch]$StageOnly, [switch]$StoreAssetsOnly)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$prior = @($env:CARGO_HOME, $env:RUSTUP_HOME, $env:Path)
function Invoke-AhpBuildStep {
    param([string]$Program, [string[]]$Options)
    & $Program @Options
    if ($LASTEXITCODE) { throw "$Program exited with code $LASTEXITCODE" }
}
Push-Location -LiteralPath $root
try {
    if (Test-Path -LiteralPath "$PSScriptRoot\.tools\cargo\bin\cargo.exe") {
        $env:CARGO_HOME = "$PSScriptRoot\.tools\cargo"
        $env:RUSTUP_HOME = "$PSScriptRoot\.tools\rustup"
        $env:Path = "$env:CARGO_HOME\bin;$env:Path"
    }
    if (-not (Get-Command cargo -ErrorAction Ignore)) { throw 'Install Rust MSVC and the Windows C++ build tools first.' }
    if (-not $StageOnly -and -not $StoreAssetsOnly -and (Get-Process -Name AHP -ErrorAction Ignore | Where-Object Path -eq "$root\AHP.exe")) {
        throw 'Close the AHP window in this checkout before rebuilding.'
    }
    foreach ($dir in @('extension','desktop')) {
        if (-not $ReuseNodeModules) {
            Invoke-AhpBuildStep 'npm.cmd' @('ci','--prefix',$dir,'--no-audit','--no-fund')
        }
    }
    Set-Location -LiteralPath "$root\extension"
    Invoke-AhpBuildStep '.\node_modules\.bin\tsc.cmd' @('--noEmit')
    Invoke-AhpBuildStep '.\node_modules\.bin\vite.cmd' @('build','--config','vite.desktop.mjs')
    Set-Location -LiteralPath $PSScriptRoot
    Invoke-AhpBuildStep '.\node_modules\.bin\tauri.cmd' @('icon','mark.svg','--output','src-tauri/icons')
    if ($StoreAssetsOnly) { return }
    $prepare = @('run','--no-project','--python','3.13','python','-B','prepare.py')
    if ($StageOnly) { $prepare += '--stage-only' }
    Invoke-AhpBuildStep 'uv' $prepare
    Invoke-AhpBuildStep '.\node_modules\.bin\tauri.cmd' @('build','--bundles','nsis','--config','src-tauri/updater.json','--features','standalone-updater','--ci','--','--locked')
    $version = (Get-Content -Raw -LiteralPath 'src-tauri\tauri.conf.json' | ConvertFrom-Json).version
    $setup = 'AHP_{0}_x64-setup.exe' -f $version
    Copy-Item -LiteralPath "src-tauri\target\release\bundle\nsis\$setup" -Destination "dist\$setup" -Force
    if (-not $StageOnly) {
        Copy-Item -LiteralPath 'src-tauri\target\release\AHP.exe' -Destination "$root\AHP.exe" -Force
        Write-Output "Local app: $root\AHP.exe"
    } else {
        Write-Output "Staged app: $PSScriptRoot\src-tauri\target\release\AHP.exe"
    }
    Write-Output "Installer: $PSScriptRoot\dist\$setup"
} finally {
    $env:CARGO_HOME, $env:RUSTUP_HOME, $env:Path = $prior
    Pop-Location
}
