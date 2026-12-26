# HMZLauncher Windows EXE Build Script (PyInstaller, venv'siz global Python)
$ErrorActionPreference = "Stop"

Write-Host "[HMZLauncher] PyInstaller kontrol ediliyor..." -ForegroundColor Cyan
python -m pip show pyinstaller | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[HMZLauncher] PyInstaller kuruluyor..." -ForegroundColor Yellow
    python -m pip install pyinstaller
}

Write-Host "[HMZLauncher] HMZLauncher.exe derleniyor..." -ForegroundColor Green
python -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --onedir `
    --contents-directory "." `
    --name "HMZLauncher" `
    --icon "hmzlauncher\assets\logo.ico" `
    --add-data "hmzlauncher\assets;hmzlauncher\assets" `
    --collect-data certifi `
    --collect-submodules minecraft_launcher_lib `
    main.py

Write-Host ""
Write-Host "[HMZLauncher] Derleme tamamlandi: dist\HMZLauncher\HMZLauncher.exe" -ForegroundColor Green
Write-Host "[HMZLauncher] Inno Setup ile installer olusturmak icin: installer\hmzlauncher.iss" -ForegroundColor Cyan
