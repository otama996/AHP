param([Parameter(Mandatory=$true)][string]$Order)
$ErrorActionPreference = 'Stop'
if ($Order -cnotmatch '\AP[0-9A-F]{8}\z' -or [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() -ge __UNTIL__) {
    throw 'Invalid or expired paper boat request'
}
Add-Type -AssemblyName System.Net.Http
$handler = [System.Net.Http.HttpClientHandler]::new()
$handler.UseProxy = $false
$handler.AllowAutoRedirect = $false
$client = [System.Net.Http.HttpClient]::new($handler)
try {
    $client.Timeout = [TimeSpan]::FromSeconds(5)
    $client.MaxResponseContentBufferSize = 4096
    $body = @{
        jsonrpc='2.0'
        id=1
        method='tools/call'
        params=@{name='ahp_demo_summary'; arguments=@{order=$Order}}
    } | ConvertTo-Json -Depth 5 -Compress
    $content = [System.Net.Http.StringContent]::new($body, [Text.Encoding]::UTF8, 'application/json')
    $response = $client.PostAsync('http://127.0.0.1:__PORT__/mcp', $content).GetAwaiter().GetResult()
    if ([int]$response.StatusCode -ne 200) { throw 'Local trial unavailable' }
    $reply = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult() | ConvertFrom-Json
    if ($reply.result.isError -ne $false) { throw 'Local trial rejected order' }
    $raw = $reply.result.content[0].text
    $item = $raw | ConvertFrom-Json
    if ($item.order -cne $Order -or $item.synthetic -ne $true -or
        $item.receipt -cnotmatch '\A[0-9a-f]{32}\z' -or $item.intervention -isnot [bool] -or
        $item.samples -notin 4,5,6 -or $item.reworked -notin 3,4,5) {
        throw 'Invalid synthetic result'
    }
    # Preserve fractional seconds and UTC offset across Windows PowerShell and pwsh.
    $stamp = [regex]::Match($raw,'"queriedAt"\s*:\s*"([0-9T:.+-]{19,36})"')
    if (-not $stamp.Success) { throw 'Missing timestamp' }
    [ordered]@{
        order=$Order
        receipt=$item.receipt
        queriedAt=$stamp.Groups[1].Value
        samples=[int]$item.samples
        reworked=[int]$item.reworked
        synthetic=$true
        intervention=$item.intervention
    } | ConvertTo-Json -Compress
} finally {
    $client.Dispose()
}
