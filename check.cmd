@echo off
setlocal
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Run setup.cmd first to install dependencies.
  exit /b 2
)
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\verify_acceptance.py" %*
exit /b %errorlevel%
