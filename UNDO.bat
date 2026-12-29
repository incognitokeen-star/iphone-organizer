@echo off
title iPhone Organizer - undo
setlocal
cd /d "%~dp0"
if not exist ".venv\ready.txt" (
  echo.
  echo   Run CHECK MY PHONE first. It sets things up.
  echo.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" move_apps.py undo
echo.
pause
