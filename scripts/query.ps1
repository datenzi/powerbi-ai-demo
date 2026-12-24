# Runs one DAX query against the model open in Power BI Desktop and prints the first value.
param([Parameter(Mandatory)][string]$Query, [string]$DesktopBin = "$env:ProgramFiles\Microsoft Power BI Desktop\bin")
$ErrorActionPreference = 'Stop'
$portFile = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\Power BI Desktop*\AnalysisServicesWorkspaces\*\Data\msmdsrv.port.txt" |
    Sort-Object LastWriteTime | Select-Object -Last 1
if (-not $portFile) { throw 'No running Power BI model was found.' }
$port = ([IO.File]::ReadAllText($portFile.FullName, [Text.Encoding]::Unicode)).Trim()
$dll = Get-ChildItem $DesktopBin -Filter '*AdomdClient.dll' | Select-Object -First 1
if (-not $dll) { throw "No ADOMD client library in $DesktopBin." }
[void][Reflection.Assembly]::LoadFrom($dll.FullName)
$connection = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection "Data Source=localhost:$port"
$connection.Open()
try {
    $command = $connection.CreateCommand()
    $command.CommandText = $Query
    $reader = $command.ExecuteReader()
    if ($reader.Read()) { [string]$reader.GetValue(0) }
} finally { $connection.Close() }
