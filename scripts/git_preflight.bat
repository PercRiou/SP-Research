@echo off
setlocal

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0git_preflight.ps1"
set EXITCODE=%ERRORLEVEL%

if not "%EXITCODE%"=="0" (
  echo.
  echo Preflight failed. Fix issues above before pushing.
)

exit /b %EXITCODE%
