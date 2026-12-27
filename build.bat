@echo off
cd /d "%~dp0"
python -m pip install --upgrade pyinstaller pystray pillow
python -m PyInstaller --noconfirm --onefile --noconsole --name ReClaude --icon reclaude.ico --add-data "reclaude.ico;." --hidden-import pystray._win32 reclaude.py
if errorlevel 1 (
  echo Build failed.
  pause
  exit /b 1
)
echo.
echo Built: dist\ReClaude.exe
echo Put ReClaude.exe in its own folder. It creates bin, www, data, logs next to itself.
pause
