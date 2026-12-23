# Builds the Python worker with PyInstaller (--onedir) and places it where Tauri expects it.
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File scripts\build-sidecar.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating virtual environment (.venv)..."
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { python -m venv .venv }
}
$py = Join-Path $root ".venv\Scripts\python.exe"
& $py -m pip install --upgrade pip
& $py -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

Remove-Item -Recurse -Force build, "dist\rewind-worker" -ErrorAction SilentlyContinue
& $py -m PyInstaller --noconfirm --onedir --name rewind-worker --paths sidecar `
    --collect-submodules comtypes --collect-submodules pycaw `
    --hidden-import winrt.windows.media.control --hidden-import winrt.windows.foundation `
    --hidden-import winrt.windows.foundation.collections --hidden-import winrt.windows.storage.streams `
    --hidden-import PIL.Image --hidden-import PIL.ImageOps `
    sidecar\main.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$bin = Join-Path $root "src-tauri\binaries"
New-Item -ItemType Directory -Force $bin | Out-Null
Remove-Item -Recurse -Force "$bin\_internal" -ErrorAction SilentlyContinue
Copy-Item "dist\rewind-worker\rewind-worker.exe" "$bin\rewind-worker-x86_64-pc-windows-msvc.exe" -Force
Copy-Item "dist\rewind-worker\_internal" "$bin\_internal" -Recurse -Force
Write-Host "Sidecar ready in src-tauri\binaries" -ForegroundColor Green
