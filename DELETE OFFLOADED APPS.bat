@echo off
title iPhone Organizer - delete offloaded apps
setlocal
cd /d "%~dp0"
if not exist ".venv\ready.txt" (
  echo.
  echo   Run CHECK MY PHONE first. It sets things up.
  echo.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" delete_apps.py
echo.
pause
