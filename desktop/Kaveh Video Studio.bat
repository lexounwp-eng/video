@echo off
setlocal
set "ROOT=%~dp0..\.."
set "PYTHON=%ROOT%\tools\python310\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"
"%PYTHON%" -m pip show PySide6 >nul 2>nul
if errorlevel 1 (
  echo PySide6 is not installed in the project Python.
  echo Install once with: "%PYTHON%" -m pip install -r "%ROOT%\desktop\requirements-desktop.txt"
  pause
  exit /b 1
)
"%PYTHON%" "%ROOT%\desktop\app\main.py"
endlocal
