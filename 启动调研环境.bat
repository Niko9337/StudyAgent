@echo off
setlocal DisableDelayedExpansion
set "RUNNER=%~dp0scripts\environment.py"
where uv.exe >nul 2>nul
if errorlevel 1 (
    echo [ERROR] uv not found. See README.md.
    exit /b 1
)
if /i "%~1"=="--check" goto check
uv run --quiet --offline --no-python-downloads --python 3.12 python "%RUNNER%" --start
if errorlevel 1 (
    echo [ERROR] Check uv, Python 3.12, Chrome, bin and ports. See README.md.
    if "%~1"=="" pause
    exit /b 1
)
exit /b 0

:check
uv run --quiet --offline --no-python-downloads --python 3.12 python "%RUNNER%"
exit /b %errorlevel%
