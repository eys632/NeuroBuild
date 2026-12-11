@echo off
setlocal
cd /d "%~dp0..\.." || exit /b 1
set "PYTHON=%CD%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
    echo Project environment unavailable. See docs\autonomous\OPERATIONS.md.
    exit /b 1
)
if /i "%~1"=="--stop" goto stop
if /i "%~1"=="--isolation" goto isolation
if /i "%~1"=="--check" goto check
if "%~1"=="" goto check
echo Usage: studio.cmd [--check ^| --isolation ^| --stop]
exit /b 2

:check
set "NEUROBUILD_DESIGN_MODEL=qwen3-coder:30b"
set "NEUROBUILD_REVIEW_MODEL=qwen3-coder:30b"
"%PYTHON%" -B scripts\agent\workbench.py --workspace studio --check
if errorlevel 1 (
    echo Check the existing VM, isolation evidence, Ollama and frontend. See docs\autonomous\OPERATIONS.md.
    exit /b 1
)
if /i "%~1"=="--check" exit /b 0
"%PYTHON%" -B scripts\agent\workbench.py --workspace studio --port 8081
exit /b %errorlevel%

:stop
"%PYTHON%" -B scripts\agent\workbench.py --workspace studio --stop
exit /b %errorlevel%

:isolation
"%PYTHON%" -B scripts\agent\autonomous.py --isolation
exit /b %errorlevel%
