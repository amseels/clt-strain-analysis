@echo off
REM Build a single-file Windows executable: dist\CLTStrain.exe
REM Needs Python 3.10+ from python.org ("Add python.exe to PATH" ticked when installing).
cd /d "%~dp0"
python -m venv .venv || goto :err
.venv\Scripts\pip install -q -r requirements.txt pyinstaller==6.22.3 || goto :err
.venv\Scripts\pyinstaller --noconfirm --clean CLTStrain.spec || goto :err
echo.
echo Done: dist\CLTStrain.exe
pause
exit /b 0
:err
echo Build failed.
pause
exit /b 1
