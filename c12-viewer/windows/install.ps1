# C12 Viewer - Windows install. Run "Install.bat" (double-click); it calls this.
# Creates .venv with the app's packages and puts "C12 Viewer" shortcuts on the
# Desktop and in the Start menu. Safe to run again (e.g. after moving the folder).
$ErrorActionPreference = 'Stop'
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root
Write-Host "== C12 Viewer: Windows install ==" -ForegroundColor Cyan
Write-Host "Folder: $Root"

function Fail($msg) {
    Write-Host "`nERROR: $msg" -ForegroundColor Red
    Read-Host "Press Enter to close"
    exit 1
}

# 1. Python 3.9+ (the py launcher first; "python" may be the Microsoft Store stub)
$py = $null
foreach ($cand in @(@('py', '-3'), @('python'))) {
    $exe = $cand[0]; $pre = @($cand | Select-Object -Skip 1)
    if (Get-Command $exe -ErrorAction SilentlyContinue) {
        & $exe @pre -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" 2>$null
        if ($LASTEXITCODE -eq 0) { $py = $cand; break }
    }
}
$venvPy = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) {
    if (-not $py) {
        Fail "Python 3.9 or newer is not installed.`nInstall it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then run Install.bat again."
    }
    Write-Host "Creating the Python environment (.venv)..."
    $exe = $py[0]; $pre = @($py | Select-Object -Skip 1)
    & $exe @pre -m venv (Join-Path $Root '.venv')
    if ($LASTEXITCODE -ne 0) { Fail "Could not create the Python environment." }
}

# 2. Packages
Write-Host "Installing packages (PySide6, PyAV) - the first time takes a few minutes..."
& $venvPy -m pip install --disable-pip-version-check -q --upgrade pip
& $venvPy -m pip install --disable-pip-version-check -r (Join-Path $Root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { Fail "Installing the packages failed (see the messages above)." }
& $venvPy -c "import PySide6, av"
if ($LASTEXITCODE -ne 0) { Fail "PySide6 / PyAV did not install correctly." }

# 3. Shortcuts (pythonw = no console window)
$target = Join-Path $Root '.venv\Scripts\pythonw.exe'
$shell = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
    $lnk = $shell.CreateShortcut((Join-Path $dir 'C12 Viewer.lnk'))
    $lnk.TargetPath = $target
    $lnk.Arguments = '"' + (Join-Path $Root 'app.py') + '"'
    $lnk.WorkingDirectory = $Root
    $lnk.IconLocation = (Join-Path $Root 'assets\icon.ico')
    $lnk.Description = 'Live video and gimbal control for the Skydroid C12'
    $lnk.Save()
}

Write-Host "`nDone! 'C12 Viewer' is on your Desktop and in the Start menu." -ForegroundColor Green
Write-Host "The shortcut runs the app from $Root - if you move that folder, run Install.bat again."
Write-Host "First launch: if Windows Firewall asks, allow access (tick Private AND Public networks)."
Read-Host "Press Enter to close"
