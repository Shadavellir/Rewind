# One command to produce the Windows installers.
#   powershell -ExecutionPolicy Bypass -File scripts\build-all.ps1
# Needs: Python 3.12, Node.js 20+, Rust (rustup, stable, MSVC toolchain), WebView2 (preinstalled on Windows 10/11).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

& "$PSScriptRoot\build-sidecar.ps1"
npm install
if ($LASTEXITCODE -ne 0) { throw "npm install failed" }
npm run tauri build
if ($LASTEXITCODE -ne 0) { throw "tauri build failed" }

Write-Host ""
Write-Host "Done. Installers:" -ForegroundColor Green
Get-ChildItem "src-tauri\target\release\bundle" -Recurse -Include *.exe, *.msi | ForEach-Object { Write-Host "  $($_.FullName)" }
