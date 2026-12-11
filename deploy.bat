@echo off
rem Runs scripts\deploy.ps1 without changing the PowerShell execution policy. Arguments are passed through.
chcp 65001 >nul
cd /d "%~dp0"
where pwsh >nul 2>&1
if %errorlevel%==0 (
  pwsh -NoProfile -ExecutionPolicy Bypass -File "scripts\deploy.ps1" %*
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\deploy.ps1" %*
)
pause
