@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo  Where Was I? -- PyInstaller Build Script
echo ============================================
echo.

:: ── Find Python 3.12 ──
set PY312=%LOCALAPPDATA%\Programs\Python\Python312\python.exe
echo Checking: %PY312%
if exist "%PY312%" goto FOUND

set PY312=C:\Python312\python.exe
echo Checking: %PY312%
if exist "%PY312%" goto FOUND

:: Try py launcher
where py >nul 2>&1
if not errorlevel 1 (
    py -3.12 --version >nul 2>&1
    if not errorlevel 1 (
        set PY312=py -3.12
        goto FOUND
    )
)

echo ERROR: Python 3.12 not found.
echo Open CMD and run: where python
echo Paste the result so we can fix this.
pause & exit /b 1

:FOUND
echo Using: %PY312%
echo.

:: ── Install dependencies ──
echo [1/3] Installing dependencies...
%PY312% -m pip install --upgrade pyinstaller customtkinter pystray keyboard psutil pillow pywin32
if errorlevel 1 (
    echo.
    echo ERROR: pip install failed. See error above.
    pause & exit /b 1
)
echo       Done.
echo.

:: ── Generate ICO ──
if not exist "assets\where_was_i.ico" (
    echo [2/3] Generating icon...
    %PY312% -c "from PIL import Image; import os; src='assets/logo_1024.png'; ico='assets/where_was_i.ico'; img=Image.open(src).convert('RGBA') if os.path.exists(src) else None; sizes=[(256,256),(128,128),(64,64),(48,48),(32,32),(16,16)]; imgs=[img.resize(s,Image.LANCZOS) for s in sizes]; imgs[0].save(ico,format='ICO',sizes=sizes,append_images=imgs[1:]) if img else print('WARNING: logo not found')"
) else (
    echo [2/3] Icon already exists, skipping.
)
echo.

:: ── Patch spec to enable icon ──
%PY312% -c "import pathlib; p=pathlib.Path('where_was_i.spec'); p.write_text(p.read_text().replace(\"# icon='assets/where_was_i.ico',\", \"icon='assets/where_was_i.ico',\"))"

:: ── Build ──
echo [3/3] Building EXE (this takes 1-3 minutes)...
%PY312% -m PyInstaller where_was_i.spec --clean --noconfirm
if errorlevel 1 (
    echo.
    echo ERROR: PyInstaller failed. See output above.
    pause & exit /b 1
)

echo.
echo ============================================
echo  Build complete!  dist\WhereWasI.exe
echo ============================================
echo.
explorer dist
pause
