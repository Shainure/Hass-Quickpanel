<#
.SYNOPSIS
  Sets up the Python runtime for the online HASS Quickpanel installer.

.DESCRIPTION
  Runs once during setup, after the program files are in place. It creates
  AppDir\python with Python 3.12 and the packages the program needs
  (requirements-windows.txt: PySide6 and truststore). The layout matches the
  full installer, so the shortcuts, autostart entry and panel process all
  start AppDir\python\pythonw.exe as before.

  Mode download  downloads the official embeddable Python 3.12 from python.org
                 and installs pip and the packages from PyPI.
  Mode existing  makes a virtual environment from a Python 3.12 the user
                 already has. That Python must stay installed.

  If the runtime already works (an update, or a repeated run), it is kept.

  Writes progress to -Log. Exit code 0 means the runtime is ready.
#>

param(
    [Parameter(Mandatory = $true)] [string]$AppDir,
    [Parameter(Mandatory = $true)] [ValidateSet("download", "existing")] [string]$Mode,
    [string]$ExistingPython = "",
    [string]$PythonVersion = "3.12.10",
    [Parameter(Mandatory = $true)] [string]$Requirements,
    [Parameter(Mandatory = $true)] [string]$Log
)

$ErrorActionPreference = "Stop"

# Windows PowerShell 5.1 defaults to older TLS versions that python.org refuses.
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

Set-Content -Path $Log -Value "" -Encoding ASCII

function Say([string]$Text) {
    Add-Content -Path $Log -Value $Text -Encoding ASCII
}

function Invoke-Checked([string]$File, [string[]]$Arguments, [string]$What) {
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit code $LASTEXITCODE)." }
}

# Expected SHA-256 of each download. A file that does not match is refused,
# so a changed or tampered download never runs. Update these together with
# $PythonVersion, and when bootstrap.pypa.io publishes a new get-pip.py.
$PythonEmbedSha256 = "4ACBED6DD1C744B0376E3B1CF57CE906F9DC9E95E68824584C8099A63025A3C3"
$GetPipSha256 = "5E94C07A6EDD97B0253953E677990ADD4F01A9AE5A56EE3FF00FBFA17156985F"

function Get-Download([string]$Url, [string]$Path, [string]$ExpectedSha256) {
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            Invoke-WebRequest -Uri $Url -OutFile $Path -UseBasicParsing
            $Actual = (Get-FileHash -Path $Path -Algorithm SHA256).Hash
            if ($Actual -ne $ExpectedSha256) {
                Remove-Item $Path -ErrorAction SilentlyContinue
                throw "The download from $Url does not match the expected checksum."
            }
            return
        }
        catch {
            if ($attempt -eq 3) {
                throw "Could not download $Url. Check the internet connection. $($_.Exception.Message)"
            }
            Start-Sleep -Seconds (5 * $attempt)
        }
    }
}

try {
    $Runtime = Join-Path $AppDir "python"
    $RuntimePython = Join-Path $Runtime "python.exe"

    # Already set up (an update, or a repeated run): keep it.
    if (Test-Path $RuntimePython) {
        # A broken runtime prints a traceback. Under "Stop" that would end the
        # script, so this one check continues past the error output.
        $ErrorActionPreference = "Continue"
        & $RuntimePython -c "import PySide6.QtWebEngineWidgets, truststore" *> $null
        $Working = ($LASTEXITCODE -eq 0)
        $ErrorActionPreference = "Stop"

        if ($Working) {
            Say "The Python runtime is already in place."
            exit 0
        }
    }

    Remove-Item -Recurse -Force $Runtime -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force -Path $Runtime | Out-Null

    if ($Mode -eq "download") {
        Say "Downloading Python $PythonVersion."

        $Zip = Join-Path $env:TEMP "hq-python-embed-$PythonVersion.zip"
        Get-Download "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip" $Zip $PythonEmbedSha256
        Expand-Archive -Path $Zip -DestinationPath $Runtime -Force
        Remove-Item $Zip -ErrorAction SilentlyContinue

        # The embeddable Python ignores the script's folder. It reads this file
        # for the paths to search: the app's src folder and site-packages.
        $Pth = Get-ChildItem -Path $Runtime -Filter "python*._pth" | Select-Object -First 1
        # One value per line. (A "+" joined to a list would merge the lines.)
        $ZipName = $Pth.BaseName + ".zip"
        $PthLines = @($ZipName, ".", "..\src", "Lib\site-packages", "import site")
        Set-Content -Path $Pth.FullName -Value $PthLines -Encoding ASCII

        Say "Installing pip."
        $GetPip = Join-Path $env:TEMP "hq-get-pip.py"
        Get-Download "https://bootstrap.pypa.io/get-pip.py" $GetPip $GetPipSha256
        Invoke-Checked $RuntimePython @($GetPip, "--no-warn-script-location") "Installing pip"
        Remove-Item $GetPip -ErrorAction SilentlyContinue
    }
    else {
        if (-not (Test-Path $ExistingPython)) {
            throw "The Python you chose was not found: $ExistingPython"
        }

        $Version = (& $ExistingPython -c "import sys; print('%d.%d' % sys.version_info[:2])").Trim()
        if ($LASTEXITCODE -ne 0 -or $Version -ne "3.12") {
            throw "The Python you chose is version $Version. HASS Quickpanel needs Python 3.12."
        }

        # The program runs this copy of Python. It is the Python you chose,
        # copied with the DLLs it loads from its own folder. Its standard
        # library stays where it is, so that Python must remain installed.
        # (A virtual environment does not work here: Python would not use its
        # site-packages when the copy runs from this folder.)
        $Base = Split-Path $ExistingPython -Parent
        Say "Copying the Python 3.12 runtime from $Base."
        Copy-Item (Join-Path $Base "python.exe") $RuntimePython -Force
        Copy-Item (Join-Path $Base "pythonw.exe") (Join-Path $Runtime "pythonw.exe") -Force
        Get-ChildItem -Path $Base -Filter "python3*.dll" | Copy-Item -Destination $Runtime -Force
        Get-ChildItem -Path $Base -Filter "vcruntime*.dll" | Copy-Item -Destination $Runtime -Force

        # The same search-path file the download mode writes, but with the
        # standard library given by absolute path.
        @(
            (Join-Path $Base "python312.zip"),
            (Join-Path $Base "DLLs"),
            (Join-Path $Base "Lib"),
            "..\src",
            "Lib\site-packages",
            "import site"
        ) | Set-Content -Path (Join-Path $Runtime "python312._pth") -Encoding ASCII
    }

    Say "Installing PySide6 and truststore. This takes several minutes."
    if ($Mode -eq "download") {
        Invoke-Checked $RuntimePython @(
            "-m", "pip", "install", "--no-warn-script-location", "--disable-pip-version-check",
            "-r", $Requirements
        ) "Installing PySide6"
    }
    else {
        # Install with the chosen Python's pip into the runtime's site-packages.
        Invoke-Checked $ExistingPython @(
            "-m", "pip", "install", "--no-warn-script-location", "--disable-pip-version-check",
            "--target", (Join-Path $Runtime "Lib\site-packages"),
            "-r", $Requirements
        ) "Installing PySide6"
    }

    & $RuntimePython -c "import PySide6.QtWebEngineWidgets, truststore"
    if ($LASTEXITCODE -ne 0) { throw "The installed packages do not import." }

    # Remove what the program does not use at run time (as the full build does).
    $SitePackages = Join-Path $Runtime "Lib\site-packages"
    $Unneeded = @(
        "pip", "pip-*.dist-info", "setuptools", "setuptools-*.dist-info",
        "shiboken6_generator", "shiboken6_generator-*.dist-info",
        "PySide6\scripts", "PySide6\examples", "PySide6\include"
    )
    foreach ($Item in $Unneeded) {
        Get-ChildItem -Path (Join-Path $SitePackages $Item) -ErrorAction SilentlyContinue |
            Remove-Item -Recurse -Force
    }
    Get-ChildItem -Path $Runtime -Recurse -Directory -Filter "__pycache__" |
        Remove-Item -Recurse -Force

    Say "Done."
    exit 0
}
catch {
    Say ("Error: " + $_.Exception.Message)
    exit 1
}
