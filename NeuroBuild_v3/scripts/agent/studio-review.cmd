@echo off
setlocal
cd /d "%~dp0..\.." || exit /b 1
set "NEUROBUILD_REVIEW_BUILD=1"
set "NEUROBUILD_DESIGN_MODEL=qwen3-coder:30b"
set "NEUROBUILD_REVIEW_MODEL=qwen3-coder:30b"
set "PYTHON=%CD%\.venv\Scripts\python.exe"
if /i "%~1"=="--stop" goto stop
if /i "%~1"=="--check" goto check
if "%~1"=="" goto check
echo Usage: studio-review.cmd [--check ^| --stop]
exit /b 2

:check
"%PYTHON%" -B scripts\agent\workbench.py --workspace studio-review --check
if errorlevel 1 exit /b 1
if /i "%~1"=="--check" exit /b 0
"%PYTHON%" -B scripts\agent\workbench.py --workspace studio-review --port 8082
exit /b %errorlevel%

:stop
"%PYTHON%" -B scripts\agent\workbench.py --workspace studio-review --stop
exit /b %errorlevel%
