@echo off
setlocal
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -File "%~dp0Maintenance.ps1"
set "result=%ERRORLEVEL%"
pause
exit /b %result%
