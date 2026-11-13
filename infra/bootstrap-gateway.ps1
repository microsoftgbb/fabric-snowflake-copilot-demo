# Bootstrap (Windows PowerShell 5.1): install PowerShell 7, then run install-gateway.ps1 under pwsh.
param([string]$ScriptB64, [string]$ArgsB64)
$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$pwsh = "C:\Program Files\PowerShell\7\pwsh.exe"
if (-not (Test-Path $pwsh)) {
  New-Item -ItemType Directory -Force -Path C:\Temp | Out-Null
  Invoke-WebRequest -Uri "https://github.com/PowerShell/PowerShell/releases/download/v7.4.6/PowerShell-7.4.6-win-x64.msi" -OutFile C:\Temp\pwsh.msi -UseBasicParsing
  Start-Process msiexec.exe -ArgumentList "/i C:\Temp\pwsh.msi /qn ADD_PATH=1" -Wait
}
$script = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($ScriptB64))
Set-Content -Path C:\Temp\install-gateway.ps1 -Value $script -Encoding UTF8
$argList = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($ArgsB64)) | ConvertFrom-Json
$a = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "C:\Temp\install-gateway.ps1")
foreach ($p in $argList.PSObject.Properties) { $a += "-$($p.Name)"; $a += "$($p.Value)" }
& $pwsh @a 2>&1 | Out-String
Remove-Item C:\Temp\install-gateway.ps1 -Force
