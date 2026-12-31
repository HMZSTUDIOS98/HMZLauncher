# HMZLauncher Inno Setup Builder (Sadece Setup + Portable ZIP + SHA256SUMS.txt olusturur, EXE'yi tekrar derlemez)
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$AppVersion = "NT-5.2-alpha-C137"
$DistAppDir = Join-Path $Root "dist\HMZLauncher"
$ExePath = Join-Path $DistAppDir "HMZLauncher.exe"
$InstallerScript = Join-Path $Root "installer\hmzlauncher.iss"
$InstallerOutDir = Join-Path $Root "dist\installer"
$PortableZip = Join-Path $Root "dist\HMZLauncher-$AppVersion-portable.zip"
$SetupExe = Join-Path $InstallerOutDir "HMZLauncher-Setup-$AppVersion.exe"
$ShaFile = Join-Path $InstallerOutDir "SHA256SUMS.txt"

Write-Host "=======================================================" -ForegroundColor Magenta
Write-Host "  HMZLauncher $AppVersion - Inno Setup Olusturucu" -ForegroundColor White
Write-Host "=======================================================" -ForegroundColor Magenta
Write-Host ""

# 1. Verify pre-built EXE exists
if (-not (Test-Path $ExePath)) {
    throw "Derlenmis EXE bulunamadi: $ExePath`nOnce '.\build_exe.ps1' calistir."
}
Write-Host "[1/3] Hazir EXE bulundu: $ExePath" -ForegroundColor Green

# 2. Create portable ZIP package
Write-Host "[2/3] Tasinabilir ZIP paketi olusturuluyor..." -ForegroundColor Cyan
New-Item -ItemType Directory -Force -Path $InstallerOutDir | Out-Null
if (Test-Path $PortableZip) { Remove-Item $PortableZip -Force }
Compress-Archive -Path "$DistAppDir\*" -DestinationPath $PortableZip -CompressionLevel Optimal
Write-Host "  -> Hazir: $PortableZip" -ForegroundColor Green

# 3. Find Inno Setup Compiler (ISCC.exe — v7 & v6 on D: and C:) and compile Setup EXE
Write-Host "[3/3] Inno Setup (ISCC.exe) ile Setup derleniyor..." -ForegroundColor Cyan
$IsccCandidates = @(
    (Get-Command "ISCC.exe" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
    "D:\Inno Setup 7\ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 7\ISCC.exe",
    "C:\Program Files\Inno Setup 7\ISCC.exe",
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 7\ISCC.exe"),
    "D:\Inno Setup 6\ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe",
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
) | Where-Object { $_ -and (Test-Path $_) }

$IsccPath = $IsccCandidates | Select-Object -First 1

if (-not $IsccPath) {
    throw "Inno Setup (ISCC.exe) bulunamadi."
}

Write-Host "  -> Kullanilan derleyici: $IsccPath" -ForegroundColor Green
& $IsccPath $InstallerScript
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $SetupExe)) {
    throw "Inno Setup derlemesi basarisiz oldu."
}

# Generate SHA256SUMS.txt
$SetupHash = (Get-FileHash -Path $SetupExe -Algorithm SHA256).Hash.ToLower()
$ZipHash = (Get-FileHash -Path $PortableZip -Algorithm SHA256).Hash.ToLower()

$ShaLines = @(
    "$SetupHash  $(Split-Path -Leaf $SetupExe)",
    "$ZipHash  $(Split-Path -Leaf $PortableZip)"
)
Set-Content -Path $ShaFile -Value $ShaLines -Encoding Ascii

Write-Host ""
Write-Host "=======================================================" -ForegroundColor Green
Write-Host "  TAMAMLANDI!" -ForegroundColor Green
Write-Host "  Inno Setup   : $SetupExe" -ForegroundColor White
Write-Host "  Portable ZIP : $PortableZip" -ForegroundColor White
Write-Host "  SHA-256 File : $ShaFile" -ForegroundColor White
Write-Host "-------------------------------------------------------" -ForegroundColor DarkGray
Write-Host "  Setup SHA256 : $SetupHash" -ForegroundColor Cyan
Write-Host "  ZIP   SHA256 : $ZipHash" -ForegroundColor Cyan
Write-Host "=======================================================" -ForegroundColor Green
