@echo off
rem Yuliu one-click launcher for Windows. Double-click this file.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [Yuliu] First run: creating a local Python environment and installing dependencies...
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3 -m venv .venv
  ) else (
    python -m venv .venv
  )
  if errorlevel 1 goto :fail
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  if errorlevel 1 goto :fail
  ".venv\Scripts\python.exe" -m pip install -e .
  if errorlevel 1 goto :fail
)
if "%YULIU_LAUNCHER_CONSOLE%"=="1" (
  ".venv\Scripts\python.exe" -m yuliu %*
  exit /b %ERRORLEVEL%
)
if exist ".venv\Scripts\pythonw.exe" (
  start "" ".venv\Scripts\pythonw.exe" -m yuliu %*
) else (
  ".venv\Scripts\python.exe" -m yuliu %*
)
exit /b 0
:fail
echo [Yuliu] Could not prepare the environment. Install Python 3.10+ and try again.
pause
exit /b 1
