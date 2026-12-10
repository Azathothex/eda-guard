@echo off
setlocal
set "GH_EXE=%~dp0..\tools\github-cli\gh_2.106.1_windows_amd64\bin\gh.exe"
if not exist "%GH_EXE%" (
  echo GitHub CLI was not found in this local project.
  pause
  exit /b 1
)
"%GH_EXE%" auth login --hostname github.com --git-protocol https --web
set "LOGIN_EXIT=%ERRORLEVEL%"
if not "%LOGIN_EXIT%"=="0" (
  echo GitHub login did not complete.
  pause
  exit /b %LOGIN_EXIT%
)
"%GH_EXE%" auth status --hostname github.com
pause
