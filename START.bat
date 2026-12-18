@echo off
setlocal
cd /d "%~dp0" || goto :error
if not exist "backend\.venv\Scripts\python.exe" goto :error
"backend\.venv\Scripts\python.exe" duomind_windows.py start
if not errorlevel 1 exit /b 0
:error
echo Demarrage impossible. Verifiez INSTALL.bat, les ports et le message ci-dessus.
if not defined DUOMIND_UNATTENDED pause
exit /b 1

