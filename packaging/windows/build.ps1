<#
.SYNOPSIS
  Builds the Windows installer: dist\HASS-Quickpanel-Setup-<version>.exe

.DESCRIPTION
  Makes a folder with an embeddable Python, the requirements (PySide6 and
  truststore), the app's source and assets, then compiles two setup programs
  with Inno Setup:
    HASS-Quickpanel-Setup-<version>-<build>.exe         everything in one file (large)
    HASS-Quickpanel-Online-Setup-<version>-<build>.exe  small; downloads Python and
                                                 PySide6 during setup
  The result is a per-user install: no administrator rights are needed to
  install or to update.

  Needs: Windows 10 or 11, internet access, and Inno Setup 6
  (winget install JRSoftware.InnoSetup).

  Run from anywhere:  powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1
#>

param(
    # Version of the embeddable Python to ship (3.12 matches requirements-windows.txt).
    [string]$PythonVersion = "3.12.10",

    # Path to ISCC.exe when it is not in the default place.
    [string]$Iscc = ""
)

$ErrorActionPreference = "Stop"

$Root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $Root

$VersionLine = Select-String -Path "src\version.py" -Pattern '__version__ = "(.+)"'
$Version = $VersionLine.Matches[0].Groups[1].Value

Write-Host "Building HASS Quickpanel $Version"

$Build = Join-Path $Root "build"
$Stage = Join-Path $Build "stage"
$Cache = Join-Path $Build "downloads"
$Dist = Join-Path $Root "dist"

# Expected SHA-256 of each download. A file that does not match is refused, so
# a changed or tampered download never goes into the installer. These are the
# same values as in setup-runtime.ps1. Update both files together with
# $PythonVersion, and when bootstrap.pypa.io publishes a new get-pip.py.
$PythonEmbedSha256 = "4ACBED6DD1C744B0376E3B1CF57CE906F9DC9E95E68824584C8099A63025A3C3"
$GetPipSha256 = "5E94C07A6EDD97B0253953E677990ADD4F01A9AE5A56EE3FF00FBFA17156985F"

# Downloads a file unless a cached copy already matches the checksum. A cached
# copy that does not match is deleted and fetched again.
function Get-Verified([string]$Url, [string]$Path, [string]$ExpectedSha256) {
    if (Test-Path $Path) {
        if ((Get-FileHash -Path $Path -Algorithm SHA256).Hash -eq $ExpectedSha256) { return }
        Remove-Item $Path
    }

    Invoke-WebRequest -Uri $Url -OutFile $Path

    $Actual = (Get-FileHash -Path $Path -Algorithm SHA256).Hash
    if ($Actual -ne $ExpectedSha256) {
        Remove-Item $Path -ErrorAction SilentlyContinue
        throw "The download from $Url does not match the expected checksum ($Actual)."
    }
}

Remove-Item -Recurse -Force $Stage -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $Stage, $Cache, $Dist, (Join-Path $Stage "assets") | Out-Null

# ------------------------------------------------------------------
# 1. Embeddable Python
# ------------------------------------------------------------------

$PythonDir = Join-Path $Stage "python"
$Zip = Join-Path $Cache "python-$PythonVersion-embed-amd64.zip"

Get-Verified "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip" $Zip $PythonEmbedSha256

Expand-Archive -Path $Zip -DestinationPath $PythonDir -Force

# The embeddable Python ignores the script's folder and reads only this file.
# It lists where the app's modules are, and enables site-packages (for pip).
$Pth = Get-ChildItem -Path $PythonDir -Filter "python*._pth" | Select-Object -First 1
$ZipName = $Pth.BaseName + ".zip"

@(
    $ZipName,
    ".",
    "..\src",
    "Lib\site-packages",
    "import site"
) | Set-Content -Path $Pth.FullName -Encoding ASCII

$Python = Join-Path $PythonDir "python.exe"

# ------------------------------------------------------------------
# 2. pip, then the requirements into the embedded Python
# ------------------------------------------------------------------

$GetPip = Join-Path $Cache "get-pip.py"

Get-Verified "https://bootstrap.pypa.io/get-pip.py" $GetPip $GetPipSha256

& $Python $GetPip --no-warn-script-location
if ($LASTEXITCODE -ne 0) { throw "get-pip failed" }

& $Python -m pip install --no-warn-script-location -r (Join-Path $Root "requirements-windows.txt")
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

# ------------------------------------------------------------------
# 3. Remove what the app does not need at run time
# ------------------------------------------------------------------

$SitePackages = Join-Path $PythonDir "Lib\site-packages"

# Dev-only tools and caches. Kept to what is certainly unused at run time.
$Unneeded = @(
    "pip",
    "pip-*.dist-info",
    "setuptools",
    "setuptools-*.dist-info",
    "shiboken6_generator",
    "shiboken6_generator-*.dist-info",
    "PySide6\scripts",
    "PySide6\examples",
    "PySide6\include"
)

foreach ($Item in $Unneeded) {
    Get-ChildItem -Path (Join-Path $SitePackages $Item) -ErrorAction SilentlyContinue |
        Remove-Item -Recurse -Force
}

Get-ChildItem -Path $PythonDir -Recurse -Directory -Filter "__pycache__" |
    Remove-Item -Recurse -Force

# ------------------------------------------------------------------
# 4. The app: source, assets, licence
# ------------------------------------------------------------------

Copy-Item -Path (Join-Path $Root "src") -Destination $Stage -Recurse -Force
Get-ChildItem -Path $Stage -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

Copy-Item -Path (Join-Path $Root "assets\*") -Destination (Join-Path $Stage "assets") -Recurse -Force
Copy-Item -Path (Join-Path $Root "LICENSE") -Destination $Stage -Force
Copy-Item -Path (Join-Path $Root "README.md") -Destination $Stage -Force

# ------------------------------------------------------------------
# 5. Icon, rendered from the bundled SVG with the app's own code
# ------------------------------------------------------------------

$BackendFolder = Join-Path $Root "src\backends\windows"
$IconTarget = Join-Path $Stage "assets\hass-quickpanel.ico"

& $Python -c "import sys; sys.path.insert(0, r'$BackendFolder'); import install_shortcut as s; sys.exit(0 if s.make_icon(r'$IconTarget') else 1)"
if ($LASTEXITCODE -ne 0) { throw "could not render the icon" }

# ------------------------------------------------------------------
# 6. The setup program
# ------------------------------------------------------------------

if (-not $Iscc) {
    $Candidates = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
        "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe"
    )
    $Iscc = $Candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}

if (-not $Iscc -or -not (Test-Path $Iscc)) {
    throw "Inno Setup 6 (ISCC.exe) was not found. Install it with: winget install JRSoftware.InnoSetup"
}

# ------------------------------------------------------------------
# 7. The online setup: the same program without python\. Setup downloads
#    Python and the packages (or uses a Python 3.12 the user picks).
# ------------------------------------------------------------------

# Stamps the staged copy with its build identifier, for example a3f9c2e.b12:
# a short hash of the shipped files plus a counter kept in build\build-counter.txt.
# The hash is the one packaging\stamp_build.py computes, so both agree.
function Write-BuildStamp([string]$StageRoot, [string]$CounterFile) {
    $Files = foreach ($Folder in @("src", "assets")) {
        Get-ChildItem -Path (Join-Path $StageRoot $Folder) -Recurse -File |
            Where-Object { $_.FullName -notmatch '\\__pycache__\\' -and $_.Name -notin @("build_info.py", "hass-quickpanel.ico") }
    }

    $Hashes = @{}
    foreach ($File in $Files) {
        $Relative = $File.FullName.Substring($StageRoot.Length + 1).Replace('\', '/')
        $Hashes[$Relative] = (Get-FileHash -Path $File.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    }

    $Keys = [string[]]@($Hashes.Keys)
    [Array]::Sort($Keys, [StringComparer]::Ordinal)
    $Text = ($Keys | ForEach-Object { "$_ $($Hashes[$_])`n" }) -join ""
    $Digest = [Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($Text))
    $Short = (($Digest | ForEach-Object { $_.ToString("x2") }) -join "").Substring(0, 7)

    $Counter = 0
    if (Test-Path $CounterFile) { $Counter = [int](Get-Content $CounterFile -Raw).Trim() }
    $Counter++
    New-Item -ItemType Directory -Force -Path (Split-Path $CounterFile) | Out-Null
    Set-Content -Path $CounterFile -Value "$Counter" -Encoding ascii

    $Build = "$Short.b$Counter"
    Set-Content -Path (Join-Path $StageRoot "src\build_info.py") -Value "BUILD = `"$Build`"" -Encoding ascii
    return $Build
}

$BuildId = Write-BuildStamp $Stage (Join-Path $Build "build-counter.txt")
Write-Host "Build identifier $BuildId"

$OnlineStage = Join-Path $Build "stage-online"
Remove-Item -Recurse -Force $OnlineStage -ErrorAction SilentlyContinue
Copy-Item -Path $Stage -Destination $OnlineStage -Recurse -Force
Remove-Item -Recurse -Force (Join-Path $OnlineStage "python")
Copy-Item -Path (Join-Path $Root "requirements-windows.txt") -Destination $OnlineStage -Force
Copy-Item -Path (Join-Path $Root "packaging\windows\setup-runtime.ps1") -Destination $OnlineStage -Force

$Iss = Join-Path $Root "packaging\windows\hass-quickpanel.iss"

$Variants = @(
    @{ Name = "full";   Stage = $Stage;       Define = @() },
    @{ Name = "online"; Stage = $OnlineStage; Define = @("/DOnline=1") }
)

foreach ($Variant in $Variants) {

    & $Iscc "/DAppVersion=$Version" "/DAppBuild=$BuildId" "/DStageDir=$($Variant.Stage)" @($Variant.Define) $Iss
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed for the $($Variant.Name) setup" }

    $Suffix = if ($Variant.Name -eq "online") { "-Online" } else { "" }
    $Setup = Join-Path $Dist "HASS-Quickpanel$Suffix-Setup-$Version-$BuildId.exe"
    $Hash = (Get-FileHash -Path $Setup -Algorithm SHA256).Hash

    "$Hash  $(Split-Path $Setup -Leaf)" | Set-Content -Path "$Setup.sha256" -Encoding ASCII

    Write-Host ""
    Write-Host "Wrote $Setup"
    Write-Host "SHA-256 $Hash"
}
