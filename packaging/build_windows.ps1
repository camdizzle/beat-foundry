# Builds Beat Foundry for Windows: dist\BeatFoundry\BeatFoundry.exe and, if Inno Setup
# is installed, dist\BeatFoundry-Setup-1.5.0.exe.
#   Right-click > Run with PowerShell, or:  powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$py = if (Get-Command python -ErrorAction SilentlyContinue) { "python" } else { "py" }
if (-not (Test-Path .venv)) { & $py -m venv .venv }
$vpy = ".\.venv\Scripts\python.exe"
& $vpy -m pip install --upgrade pip
& $vpy -m pip install -r requirements-dev.txt
& $vpy packaging\make_icon.py
& $vpy -m pytest tests -q
if ($LASTEXITCODE -ne 0) { throw "Tests failed" }
& $vpy -m PyInstaller packaging\BeatFoundry.spec --noconfirm
$p = Start-Process -FilePath "dist\BeatFoundry\BeatFoundry.exe" -ArgumentList "--selftest" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Packaged self-test failed" }
Write-Host "Self-test passed."
$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
    & $iscc packaging\installer.iss
    Write-Host "Installer: dist\BeatFoundry-Setup-1.5.0.exe"
} else {
    Write-Host "Inno Setup 6 not found (https://jrsoftware.org/isdl.php). The app itself is ready in dist\BeatFoundry."
}
