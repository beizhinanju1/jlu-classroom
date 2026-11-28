@echo off
cd /d "%~dp0"
if not exist "index.html" (
  echo index.html not found.
  pause
  exit /b 1
)
start "" "index.html"
