# Read only the local Security log. No policy changes.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
try {
    $events = Get-WinEvent -FilterHashtable @{LogName='Security'; Id=4624,4625; StartTime=(Get-Date).AddMinutes(-6)} -MaxEvents 1000
} catch {
    if ($_.FullyQualifiedErrorId -like 'NoMatchingEventsFound*') { exit 0 }
    throw
}
$events | Sort-Object RecordId | ForEach-Object {
    $data = @{}
    ([xml]$_.ToXml()).Event.EventData.Data | ForEach-Object { $data[$_.Name] = $_.'#text' }
    [ordered]@{
        ref = $_.RecordId
        ts = ([DateTimeOffset]$_.TimeCreated).ToUnixTimeSeconds()
        code = $_.Id
        user = $data.TargetUserName
        ip = $data.IpAddress
        type = $data.LogonType
    } | ConvertTo-Json -Compress
}
