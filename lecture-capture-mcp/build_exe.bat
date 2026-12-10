@echo off
REM Builds the CPU-only MCP server as a single exe: dist\lecture-capture.exe
REM Run from the repo's .venv (dependencies live there, not in global Python).
cd /d "%~dp0"

.venv\Scripts\python.exe -m pip install --upgrade pyinstaller || goto :error

.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --console ^
    --name lecture-capture ^
    --collect-all faster_whisper ^
    --collect-all ctranslate2 ^
    --collect-all av ^
    --collect-all mss ^
    --collect-submodules mcp.server ^
    --hidden-import mcp.server.mcpserver ^
    --exclude-module mcp.cli ^
    --exclude-module typer ^
    --collect-submodules scipy ^
    --hidden-import capture ^
    --hidden-import winfind ^
    --hidden-import scipy.signal ^
    --hidden-import pyaudiowpatch ^
    --exclude-module torch ^
    --exclude-module matplotlib ^
    --exclude-module tkinter ^
    mcp_server.py || goto :error

echo.
echo Build complete: %~dp0dist\lecture-capture.exe
pause
exit /b 0

:error
echo.
echo Build FAILED.
pause
exit /b 1
