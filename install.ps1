# NenKore Open-Core Windows 10/11 PowerShell Installer
# Usage: irm https://raw.githubusercontent.com/bdalnbyasma268-sketch/nenkore/main/install.ps1 | iex
$ErrorActionPreference = "Stop"

$Repo = if ($env:NENKORE_REPO) { $env:NENKORE_REPO } else { "bdalnbyasma268-sketch/nenkore" }
$Version = if ($env:NENKORE_VERSION) { $env:NENKORE_VERSION } else { "2.6.0" }
$BaseUrl = "https://github.com/$Repo/releases/download/v$Version"
$Archive = "nenkore-v$Version-windows.zip"
$InstallRoot = Join-Path $env:LOCALAPPDATA "NenKore"
$AppDir = Join-Path $InstallRoot "app"
$VenvDir = Join-Path $InstallRoot "venv"

Write-Host "=== NenKore v$Version · Windows Installer ===" -ForegroundColor Cyan

$PyCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $PyCmd) { $PyCmd = Get-Command py -ErrorAction SilentlyContinue }
if (-not $PyCmd) {
    Write-Error "Python 3.10+ is required. Download it from https://www.python.org/downloads/ and check 'Add Python to PATH'."
    exit 1
}

$TmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("nenkore-install-" + [System.Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $TmpDir | Out-Null

try {
    $ZipPath = Join-Path $TmpDir $Archive
    $SumsPath = Join-Path $TmpDir "SHA256SUMS.txt"

    Write-Host "[1/4] Downloading $Archive from GitHub Releases..."
    Invoke-WebRequest -Uri "$BaseUrl/$Archive" -OutFile $ZipPath -UseBasicParsing

    $HasSums = $false
    try {
        Invoke-WebRequest -Uri "$BaseUrl/SHA256SUMS.txt" -OutFile $SumsPath -UseBasicParsing
        $HasSums = $true
    } catch {
        Write-Host "[2/4] Checksum file unavailable, skipping verification." -ForegroundColor Yellow
    }

    if ($HasSums) {
        Write-Host "[2/4] Verifying SHA-256 checksum..."
        $Expected = (Get-Content $SumsPath | Where-Object { $_ -match [regex]::Escape($Archive) } | Select-Object -First 1) -split "\s+" | Select-Object -First 1
        if ($Expected) {
            $Actual = (Get-FileHash -Path $ZipPath -Algorithm SHA256).Hash.ToLower()
            if ($Actual -ne $Expected.ToLower()) {
                throw "SHA-256 mismatch! Expected $Expected, got $Actual"
            }
            Write-Host "      SHA-256 verified OK ($($Actual.Substring(0,16))...)" -ForegroundColor Green
        }
    }

    Write-Host "[3/4] Extracting into $InstallRoot..."
    New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null
    $ExtractTmp = Join-Path $TmpDir "extract"
    Expand-Archive -Path $ZipPath -DestinationPath $ExtractTmp -Force
    if (Test-Path $AppDir) { Remove-Item -Recurse -Force $AppDir }
    $Inner = Get-ChildItem -Path $ExtractTmp -Directory | Select-Object -First 1
    if ($Inner) { Move-Item -Path $Inner.FullName -Destination $AppDir } else { Move-Item -Path $ExtractTmp -Destination $AppDir }

    $VenvPy = Join-Path $VenvDir "Scripts\python.exe"
    if (-not (Test-Path $VenvPy)) {
        & $PyCmd.Source -m venv $VenvDir
    }
    & $VenvPy -m pip install --quiet --disable-pip-version-check "aiohttp>=3.9" "websockets>=10" "qrcode>=7.4"

    $LauncherBat = Join-Path $InstallRoot "NenKore.bat"
    @"
@echo off
setlocal
set PYTHONPATH=$AppDir\src;%PYTHONPATH%
"$VenvPy" -m tonytak_cc %*
"@ | Set-Content -Encoding ASCII -Path $LauncherBat

    $LauncherVbs = Join-Path $InstallRoot "NenKore.vbs"
    @"
Set WshShell = CreateObject("WScript.Shell")
WshShell.Run Chr(34) & "$LauncherBat" & Chr(34), 0, False
"@ | Set-Content -Encoding ASCII -Path $LauncherVbs

    Write-Host "[4/4] Creating Desktop & Start Menu shortcuts..."
    $IconPath = Join-Path $AppDir "docs\assets\nenkore.ico"
    $Wsh = New-Object -ComObject WScript.Shell
    $DesktopLnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "NenKore.lnk"
    $StartDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
    $StartLnk = Join-Path $StartDir "NenKore.lnk"

    foreach ($LnkPath in @($DesktopLnk, $StartLnk)) {
        $Sc = $Wsh.CreateShortcut($LnkPath)
        $Sc.TargetPath = "wscript.exe"
        $Sc.Arguments = "`"$LauncherVbs`""
        $Sc.WorkingDirectory = $InstallRoot
        $Sc.Description = "NenKore — Multi-Agent AI Command Studio"
        if (Test-Path $IconPath) { $Sc.IconLocation = $IconPath }
        $Sc.Save()
    }

    Write-Host ""
    Write-Host "NenKore v$Version installed successfully!" -ForegroundColor Green
    Write-Host "Double-click the NenKore icon on your Desktop or run: $LauncherBat"
} finally {
    Remove-Item -Recurse -Force $TmpDir -ErrorAction SilentlyContinue
}
