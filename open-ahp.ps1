[CmdletBinding(DefaultParameterSetName='Report')]
param(
    [Parameter(ParameterSetName='Report', Position=0)]
    [ValidateSet('overview','weekly','monthly','profile','models','pending')][string]$Report='overview',
    [Parameter(ParameterSetName='Report')][switch]$Refresh,
    [Parameter(ParameterSetName='Accept',Mandatory)][string[]]$Accept,
    [Parameter(ParameterSetName='Accept')][switch]$Reviewed,
    [Parameter(ParameterSetName='Report')][string]$Period='current',
    [Parameter(ParameterSetName='Report')][ValidateSet('joint','chatgpt','codex')][string]$Source,
    [Parameter(ParameterSetName='Report')][switch]$Demo,
    [Parameter(ParameterSetName='Browser',Mandatory)][switch]$Browser,
    [Parameter(ParameterSetName='Backend',Mandatory)][switch]$BackendOnly
)
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot 'backend\.venv\Scripts\python.exe'
$store = (Test-Path -LiteralPath "$PSScriptRoot\AppxManifest.xml" -PathType Leaf) -and
         (Test-Path -LiteralPath "$PSScriptRoot\config\store-family.txt" -PathType Leaf)
if ($store -and ($Browser -or $BackendOnly)) { throw 'The Store app only supports local reports.' }
if (-not $Browser -and -not $BackendOnly) {
    if (-not $store -and -not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Missing backend. Run .\setup-ahp.ps1 first.' }
    $options = @($Report.ToLowerInvariant(), "--period=$Period")
    if ($Source) { $options += "--source=$($Source.ToLowerInvariant())" }
    if ($Demo) { $options += '--demo' }
    if ($Refresh) { $options += '--refresh' }
    if ($PSCmdlet.ParameterSetName -eq 'Accept') {
        $options = @('accept', "--codes=$($Accept -join ',')")
        if ($Reviewed) { $options += '--reviewed' }
    }
    $before = [Console]::OutputEncoding
    try {
        [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
        if ($store) {
            & "$PSScriptRoot\AHP.exe" --ahp-cli report @options | Out-String -Stream
        } else {
            & $python -E -s "$PSScriptRoot\backend\codex_report.py" @options
        }
        $result = $LASTEXITCODE
    } finally { [Console]::OutputEncoding = $before }
    exit $result
}
$config = Get-Content -Raw -LiteralPath "$PSScriptRoot\config\local.json" | ConvertFrom-Json
if ($config.host -ne '127.0.0.1') { throw 'AHP requires loopback' }
$healthUrl = "http://127.0.0.1:$($config.port)/api/$($config.apiVersion)/health"
$dir = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'extension\dist'))
$hash = [System.Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::Unicode.GetBytes($dir))
$id = -join ($hash[0..15] | ForEach-Object { [char](97 + ($_ -shr 4)); [char](97 + ($_ -band 15)) })
if (-not $BackendOnly -and -not (Test-Path -LiteralPath "$dir\local-view.bin")) {
    throw 'Missing optional extension. Run .\setup-ahp.ps1 -Browser first.'
}
function Test-AhpHealth {
    try {
        $health = Invoke-RestMethod -Uri "${healthUrl}?instance=$id" -TimeoutSec 2 -MaximumRedirection 0
    } catch {
        if ($_.Exception.Response) { throw "Port $($config.port) is serving another installation or an unhealthy service. Check the running AHP directory." }
        return $false
    }
    if ($health.service -ne 'ahp' -or $health.status -ne 'ok' -or $health.apiVersion -ne $config.apiVersion -or $health.matched -ne $true) {
        throw "Port $($config.port) has an incompatible service. Stop the old service and restart this copy."
    }
    return $true
}
if (-not (Test-AhpHealth)) {
    $backend = Join-Path $PSScriptRoot 'backend'
    if (-not (Test-Path -LiteralPath $python)) { throw 'Missing backend. Run .\setup-ahp.ps1 first.' }
    $server = Start-Process -FilePath $python -WorkingDirectory $backend -ArgumentList 'main.py' -WindowStyle Hidden -PassThru
    for ($n = 0; $n -lt 40; $n++) {
        if ($server.HasExited -or (Test-AhpHealth)) { break }
        Start-Sleep -Milliseconds 300
    }
    if ($server.HasExited -or -not (Test-AhpHealth)) { throw 'AHP failed to start. Check the configured port and database.' }
}
Write-Output "AHP ready: $healthUrl"
if ($BackendOnly) { return }
$edge = Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe'
$profileDir = Join-Path $env:LOCALAPPDATA 'AHP\EdgeLocal'
$url = "chrome-extension://$id/index.html"
Start-Process -FilePath $edge -ArgumentList @("--user-data-dir=`"$profileDir`"", "--load-extension=`"$dir`"", '--disable-sync', '--no-first-run', '--no-default-browser-check', 'about:blank')
Write-Output 'In this Edge window, check edge://extensions/ and enable AI Human Profile before opening it.'
Write-Output $url

