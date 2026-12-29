@echo off
title iPhone Organizer - check my phone (read only)
setlocal
cd /d "%~dp0"
set "PY="
for %%V in (3.13 3.12 3.11 3.10) do if not defined PY py -%%V -c "import sys" >nul 2>nul && set "PY=py -%%V"
if not defined PY python -c "import sys; sys.exit(0 if (3,10)<=sys.version_info[:2]<=(3,13) else 1)" >nul 2>nul && set "PY=python"
if not defined PY (
  echo.
  echo   Python 3.10 to 3.13 was not found on this PC.
  echo   Get it from python.org, then run this again.
  echo.
  pause
  exit /b 1
)
if not exist ".venv\ready.txt" (
  echo.
  echo   First time only: getting the USB helper. This can take a few minutes.
  echo   It goes in this folder only. Nothing else on your PC changes.
  echo.
  %PY% -m venv .venv || goto bad
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --quiet "pymobiledevice3==11.84.0" || goto bad
  echo ok> ".venv\ready.txt"
)
".venv\Scripts\python.exe" phone_organizer.py
echo.
pause
exit /b 0
:bad
echo.
echo   The setup did not finish. Your phone was not touched.
echo   Please open an issue with this message.
echo.
pause
exit /b 1
