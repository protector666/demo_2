@echo off
setlocal
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Run setup.cmd first.
  exit /b 2
)
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\verify_mysql.py" %*
exit /b %errorlevel%
