# Runs ON the gateway VM via 'az vm run-command'. Parameters are passed as script arguments.
param(
  [string]$AppId, [string]$Secret, [string]$TenantId, [string]$RecoveryKey,
  [string]$GatewayName, [string]$AdminObjectId, [string]$Region = "centralus"
)
$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$log = "C:\heath-services-gateway-install.log"
function Log($m) { "$(Get-Date -Format s) $m" | Tee-Object -FilePath $log -Append }

if (-not (Get-PackageProvider -ListAvailable -Name NuGet -ErrorAction SilentlyContinue)) {
  Install-PackageProvider -Name NuGet -MinimumVersion 2.8.5.201 -Force | Out-Null
}
if (-not (Get-Module -ListAvailable -Name DataGateway)) {
  Set-PSRepository -Name PSGallery -InstallationPolicy Trusted
  Install-Module -Name DataGateway -Force -AllowClobber -Scope AllUsers
}
Import-Module DataGateway
Log "DataGateway module $((Get-Module DataGateway).Version)"

$sec = ConvertTo-SecureString $Secret -AsPlainText -Force
Connect-DataGatewayServiceAccount -ApplicationId $AppId -ClientSecret $sec -Tenant $TenantId | Out-Null
Log "Connected as service principal"
if (-not (Get-Service -Name PBIEgwService -ErrorAction SilentlyContinue)) {
  Log "Installing On-premises data gateway"
  Install-DataGateway -AcceptConditions
}
Log "Gateway service: $((Get-Service PBIEgwService).Status)"
$rk = ConvertTo-SecureString $RecoveryKey -AsPlainText -Force
$existing = Get-DataGatewayCluster | Where-Object { $_.Name -eq $GatewayName }
if (-not $existing) {
  Log "Registering gateway cluster $GatewayName in $Region"
  $gw = Add-DataGatewayCluster -RecoveryKey $rk -GatewayName $GatewayName -RegionKey $Region
  $id = $gw.GatewayObjectId
} else { $id = $existing.Id }
Log "Gateway cluster id: $id"
Add-DataGatewayClusterUser -GatewayClusterId $id -PrincipalObjectId $AdminObjectId -AllowedDataSourceTypes $null -Role Admin | Out-Null
Log "Added admin $AdminObjectId"

# Oracle Client for Microsoft Tools (required by the Fabric Oracle connector through a gateway).
# The InstallShield wrapper cannot run silently without a recorded setup.iss, so extract the MSI
# with /b (the wrapper exits -3 after extracting) and install it with msiexec.
if (-not (Test-Path "C:\Program Files\Oracle Client for Microsoft Tools")) {
  New-Item -ItemType Directory -Force -Path C:\Temp\ocmtx | Out-Null
  $ocmt = "C:\Temp\ocmt19.exe"
  Invoke-WebRequest -Uri "https://download.oracle.com/otn_software/odac/OracleClientForMicrosoftTools_x64_19.exe" -OutFile $ocmt -UseBasicParsing
  Start-Process -FilePath $ocmt -ArgumentList '/b"C:\Temp\ocmtx" /s /v"/qn"' -Wait | Out-Null
  $msi = Get-ChildItem C:\Temp\ocmtx -Filter *.msi | Select-Object -First 1
  $p = Start-Process msiexec.exe -ArgumentList "/i `"$($msi.FullName)`" TRANSFORMS=`"C:\Temp\ocmtx\1033.MST`" /qn /norestart" -Wait -PassThru
  Log "OCMT msiexec exit code $($p.ExitCode)"
}
# The raw MSI skips OCMT's provider configuration: register managed + unmanaged ODP.NET (GAC + machine.config).
$odp = "C:\Program Files\Oracle Client for Microsoft Tools\odp.net"
& "$odp\managed\x64\OraProvCfg.exe" /action:gac /providerpath:"$odp\managed\common\Oracle.ManagedDataAccess.dll" | Out-Null
& "$odp\managed\x64\OraProvCfg.exe" /action:config /force /product:odpm /frameworkversion:v4.0.30319 /providerpath:"$odp\managed\common\Oracle.ManagedDataAccess.dll" | Out-Null
& "$odp\bin\4\OraProvCfg.exe" /action:gac /providerpath:"$odp\bin\4\Oracle.DataAccess.dll" | Out-Null
& "$odp\bin\4\OraProvCfg.exe" /action:config /force /product:odp /frameworkversion:v4.0.30319 /providerpath:"$odp\bin\4\Oracle.DataAccess.dll" | Out-Null
Log "ODP.NET providers registered"
Restart-Service PBIEgwService
Log "Done. Service: $((Get-Service PBIEgwService).Status)"
Get-Content $log -Tail 12
