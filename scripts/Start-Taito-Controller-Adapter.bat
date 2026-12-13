@echo off
setlocal
set PROJECT_DIR=%~dp0..
set PYTHONPATH=%PROJECT_DIR%\src
if /I "%~1"=="--headless" (
  python -m densha_shinkansen headless -v
) else (
  python -m densha_shinkansen gui -v
)
if errorlevel 1 pause
