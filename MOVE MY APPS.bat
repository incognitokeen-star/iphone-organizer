@echo off
title iPhone Organizer - move my apps
setlocal
cd /d "%~dp0"
if not exist ".venv\ready.txt" (
  echo.
  echo   Run CHECK MY PHONE first. It sets things up.
  echo.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" move_apps.py
echo.
pause
