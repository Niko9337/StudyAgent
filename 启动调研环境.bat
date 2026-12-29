@echo off
set "CHROME_EXE=C:\Program Files\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME_EXE%" set "CHROME_EXE=C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"

if not exist "%CHROME_EXE%" (
    echo [ERROR] Chrome not found.
    pause
    exit /b 1
)

set "ROD_BROWSER_BIN=%CHROME_EXE%"
start "" "%CHROME_EXE%" --remote-debugging-port=9222 --user-data-dir="C:\Users\Public\StudyAgent_ChromeProfile"
start "XHS-MCP" /D "%~dp0bin" cmd /k xiaohongshu-mcp-windows-amd64.exe
