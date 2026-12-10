@echo off
rem Starts the tray app in this window, so its output is visible.
"%~dp0.venv\Scripts\python.exe" "%~dp0src\main.py" %*
pause
