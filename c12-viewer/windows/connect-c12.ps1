# Connect C12 (Windows). Run "Connect C12.bat" while this PC is on the SkydroidLink Wi-Fi.
#  - adds the route to the camera network (192.168.144.x) through the Jetson (10.42.0.1)
#  - lets C12 Viewer receive the camera's video/replies through Windows Firewall
#  - checks the camera answers, then opens C12 Viewer
# Needs administrator rights (Windows asks). The route lasts until the PC restarts.
$Cam = '192.168.144.108'; $Gw = '10.42.0.1'

$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    try {
        Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    } catch {
        Write-Host "Administrator rights are needed to add the network route." -ForegroundColor Red
        Read-Host "Press Enter to close"
    }
    exit
}

# Works both from the source folder (windows\ under the repo) and from the
# release folder (next to "C12 Viewer.exe").
$Root = if (Test-Path (Join-Path $PSScriptRoot 'C12 Viewer.exe')) { $PSScriptRoot } else { Split-Path $PSScriptRoot -Parent }
Set-Location $Root
Write-Host "== Connect C12 ==" -ForegroundColor Cyan
function Stop-Here($msg) { Write-Host "`n!! $msg" -ForegroundColor Red; Read-Host "Press Enter to close"; exit 1 }

# 1. Which network are we on?
$ips = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue)
if ($ips.IPAddress -contains $Cam) {
    Stop-Here ("This PC is using the CAMERA's address $Cam.`n" +
        "Settings -> Network & internet -> Wi-Fi -> Hardware properties -> IP assignment -> Edit -> Automatic (DHCP), then run this again.")
}
$hot = $ips | Where-Object { $_.IPAddress -like '10.42.0.*' } | Select-Object -First 1
if (-not $hot) { Stop-Here "Not on the SkydroidLink Wi-Fi (expected an address 10.42.0.x). Join it and run this again." }
Write-Host "PC Wi-Fi address: $($hot.IPAddress)  ($($hot.InterfaceAlias))"

# 2. Route to the camera network through the Jetson
Write-Host "Adding route 192.168.144.0/24 via $Gw ..."
route delete 192.168.144.0 2>&1 | Out-Null
route add 192.168.144.0 mask 255.255.255.0 $Gw IF $hot.InterfaceIndex | Out-Null
if ($LASTEXITCODE -ne 0) { Stop-Here "Adding the route failed." }

# 3. Firewall: allow C12 Viewer to receive from the camera / Jetson networks
$programs = @()
$exe = Join-Path $Root 'C12 Viewer.exe'
if (Test-Path $exe) { $programs += $exe }
$venvPy = Join-Path $Root '.venv\Scripts\python.exe'
if (Test-Path $venvPy) {
    # A venv's python.exe hands off to the base interpreter, so allow that one too.
    $base = (& $venvPy -c "import sys; print(sys._base_executable)").Trim()
    foreach ($p in @($venvPy, ($venvPy -replace 'python\.exe$', 'pythonw.exe'),
                     $base, ($base -replace 'python\.exe$', 'pythonw.exe'))) {
        if ($p -and (Test-Path $p)) { $programs += $p }
    }
}
Get-NetFirewallRule -DisplayName 'C12 Viewer*' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
foreach ($p in ($programs | Select-Object -Unique)) {
    New-NetFirewallRule -DisplayName "C12 Viewer ($p)" -Direction Inbound -Action Allow -Program $p `
        -RemoteAddress '192.168.144.0/24', '10.42.0.0/24' -Profile Any | Out-Null
}
Write-Host "Firewall: allowed $(@($programs | Select-Object -Unique).Count) program(s) to receive from the camera."

# 4. Is the camera there?
Write-Host "`nTesting the camera..."
if (Test-Connection $Cam -Count 2 -Quiet) { Write-Host "  ping $Cam : OK" -ForegroundColor Green }
else { Write-Host "  ping $Cam : no answer (is the Jetson's c12-link service running and the camera on?)" -ForegroundColor Yellow }
foreach ($port in 554, 555) {
    $c = New-Object Net.Sockets.TcpClient
    $ok = $c.ConnectAsync($Cam, $port).Wait(2000) -and $c.Connected
    $c.Close()
    Write-Host ("  video port {0}: {1}" -f $port, $(if ($ok) { 'open' } else { 'no answer' }))
}

# 5. Open C12 Viewer as the normal user (explorer.exe drops the admin rights)
$launch = if (Test-Path $exe) { $exe } else { Join-Path $Root 'windows\C12 Viewer.bat' }
Write-Host "`nOpening C12 Viewer..."
Start-Process explorer.exe -ArgumentList "`"$launch`""
Start-Sleep -Seconds 3
