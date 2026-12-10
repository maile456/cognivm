# CogniVM zero-dependency single-binary installer for Windows PowerShell
# Usage: irm https://raw.githubusercontent.com/maile456/cognivm/main/scripts/install.ps1 | iex
$ErrorActionPreference = "Stop"

$Repo = "maile456/cognivm"
$BinName = "cognivm_windows_amd64.exe"
$BaseUrl = "https://github.com/$Repo/releases/latest/download"
$InstallDir = Join-Path $env:LOCALAPPDATA "cognivm"
$TargetPath = Join-Path $InstallDir "cognivm.exe"

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
Write-Host "Downloading $BinName from GitHub Releases..." -ForegroundColor Cyan
Invoke-WebRequest -Uri "$BaseUrl/$BinName" -OutFile $TargetPath

# Optional SHA-256 verification
try {
    $checksums = (Invoke-WebRequest -Uri "$BaseUrl/checksums.txt" -UseBasicParsing).Content
    $line = ($checksums -split "`n") | Where-Object { $_ -match "\s+$BinName\s*$" } | Select-Object -First 1
    if ($line) {
        $expected = ($line.Trim() -split "\s+")[0].ToLower()
        $actual = (Get-FileHash -Path $TargetPath -Algorithm SHA256).Hash.ToLower()
        if ($actual -ne $expected) {
            Remove-Item -Force $TargetPath
            throw "SHA-256 mismatch! Expected $expected, got $actual"
        }
        Write-Host "SHA-256 verified: $actual" -ForegroundColor Green
    }
} catch {
    Write-Host "Skipping checksum verification: $($_.Exception.Message)" -ForegroundColor DarkYellow
}

# Add InstallDir to user PATH if missing
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not ($userPath -split ";" | Where-Object { $_ -eq $InstallDir })) {
    [Environment]::SetEnvironmentVariable("Path", "$userPath;$InstallDir", "User")
    $env:Path = "$env:Path;$InstallDir"
}

Write-Host ""
Write-Host "✅ Installed CogniVM to $TargetPath" -ForegroundColor Green
Write-Host "Try the 10-second zero-network demo: cognivm demo" -ForegroundColor White
