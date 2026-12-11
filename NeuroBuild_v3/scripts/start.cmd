@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
set "NEUROBUILD_REPO=%CD%"
set "NEUROBUILD_PYTHON=%NEUROBUILD_REPO%\.venv\Scripts\python.exe"
set "NEUROBUILD_NODE=%NEUROBUILD_REPO%\.tools\node-v22.21.1-win-x64"
if not exist "%NEUROBUILD_PYTHON%" (
    echo Project Python environment is missing. See README.md.
    exit /b 1
)

if /i "%~1"=="--build" goto build
if exist "frontend\dist\index.html" goto serve

:build
if exist "%NEUROBUILD_NODE%\npm.cmd" set "PATH=%NEUROBUILD_NODE%;%PATH%"
pushd frontend || exit /b 1
call npm.cmd run build
if errorlevel 1 (
    popd
    exit /b 1
)
popd

:serve
"%NEUROBUILD_PYTHON%" -B -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log
exit /b %errorlevel%
