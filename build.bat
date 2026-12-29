@echo off
setlocal
set "APP_VERSION=1.2.4"
cd /d "%~dp0"

echo [1/3] Python environment...
if not exist .venv\Scripts\python.exe (
    py -3 -m venv .venv
    if errorlevel 1 goto :err
)
call .venv\Scripts\activate.bat
python -m pip install -U pip
pip install -U pyinstaller
:: Install yt-dlp from the nightly channel (pre-release): stable releases lag behind YouTube changes
pip install -U --pre "yt-dlp[default]"
if errorlevel 1 goto :err

echo [2/3] ffmpeg + deno...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0fetch_binaries.ps1"
if errorlevel 1 goto :err

echo [3/3] PyInstaller...
if exist dist rmdir /s /q dist
pyinstaller --noconfirm --clean --onefile --windowed --name "YT-Downloader" --icon "app.ico" ^
  --collect-all yt_dlp --collect-all yt_dlp_ejs ^
  --add-binary "bin\ffmpeg.exe;bin" ^
  --add-binary "bin\ffprobe.exe;bin" ^
  --add-binary "bin\deno.exe;bin" ^
  app.py
if errorlevel 1 goto :err

echo.
echo DONE: dist\YT-Downloader.exe  (single file, everything inside)

set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" (
    echo [4/4] Inno Setup installer...
    if defined APP_VERSION (set "ISCC_ARGS=/DMyAppVersion=%APP_VERSION%")
    "%ISCC%" %ISCC_ARGS% installer.iss
    if errorlevel 1 goto :err
    echo DONE: see folder installer\
) else (
    echo Inno Setup not found - installer skipped. Install it from https://jrsoftware.org/isdl.php
)
if not defined CI pause
exit /b 0

:err
echo.
echo BUILD FAILED
if not defined CI pause
exit /b 1
