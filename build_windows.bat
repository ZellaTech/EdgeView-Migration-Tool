@echo off
echo Building EdgeView Migration Tool for Windows...

REM Clean previous builds
rmdir /s /q build 2>nul
rmdir /s /q dist 2>nul

REM Create the executable
pyinstaller --onefile ^
    --windowed ^
    --name "EdgeView Migration Tool" ^
    --icon assets\icon.ico ^
    --add-data "assets;assets" ^
    EdgeViewMigrationQt.py

echo Build complete! Output: dist\EdgeView Migration Tool.exe