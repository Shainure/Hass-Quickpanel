@echo off
rem Installs HASS Quickpanel: the Python environment, the dependencies and a
rem Start Menu entry. Run it from the repository folder.
cd /d "%~dp0"

rem Find Python 3.10 or newer: the py launcher first, then python.
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=py -3"
if not defined PY (
    python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo Python 3.10 or newer was not found.
    echo Install it with:  winget install Python.Python.3.12
    echo Then open a new window and run install.cmd again.
    exit /b 1
)

rem Qt needs the Visual C++ runtime. Most PCs have it; a fresh one may not.
reg query "HKLM\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64" /v Installed >nul 2>nul
if errorlevel 1 (
    echo Warning: the Visual C++ runtime was not found. The app will not start without it.
    echo Install it with:  winget install Microsoft.VCRedist.2015+.x64
    echo.
)

%PY% -m venv .venv || exit /b 1
".venv\Scripts\python.exe" -m pip install --upgrade pip || exit /b 1
".venv\Scripts\python.exe" -m pip install -r requirements-windows.txt || exit /b 1

".venv\Scripts\python.exe" src\backends\windows\install_shortcut.py

echo.
echo Done. Start HASS Quickpanel from the Start menu, or run hass-quickpanel.cmd
echo Run hass-quickpanel-debug.cmd instead to see its output in this window.
