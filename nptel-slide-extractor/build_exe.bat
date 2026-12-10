@echo off
REM Builds a portable single-file Windows executable: dist\NPTEL-Slides.exe
REM Double-click to run; no installation needed on the target machine.
cd /d "%~dp0"

python -m pip install --upgrade pyinstaller PyQt6 pypdf img2pdf Pillow numpy opencv-python yt-dlp imageio-ffmpeg || goto :error

python -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name NPTEL-Slides ^
    --collect-all yt_dlp ^
    --collect-all imageio_ffmpeg ^
    --hidden-import extract_slides ^
    --hidden-import nptel_hd_slides ^
    --exclude-module tkinter ^
    --exclude-module matplotlib ^
    nptel_gui.py || goto :error

echo.
echo Build complete: %~dp0dist\NPTEL-Slides.exe
pause
exit /b 0

:error
echo.
echo Build FAILED.
pause
exit /b 1
