@echo off
setlocal
cd /d "%~dp0" || goto :error
py -3.12 -c "import sys; sys.exit(sys.version_info[:2] != (3,12))" >nul 2>&1
if not errorlevel 1 goto :launcher
python -c "import sys; sys.exit(sys.version_info[:2] != (3,12))" >nul 2>&1
if errorlevel 1 goto :missing
python duomind_windows.py install
goto :result
:launcher
py -3.12 duomind_windows.py install
:result
if errorlevel 1 goto :error
echo Installation terminee. Vous pouvez lancer START.bat.
exit /b 0
:missing
echo Installer Python 3.12 64 bits et cocher Add Python to PATH.
:error
echo Echec de l'installation. Consultez le message ci-dessus.
if not defined DUOMIND_UNATTENDED pause
exit /b 1

