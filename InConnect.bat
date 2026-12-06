@echo off
setlocal
if exist "%~dp0.venv\Scripts\pythonw.exe" (
    start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0inconnect_app.py"
) else (
    start "" "%~dp0.venv\Scripts\python.exe" "%~dp0inconnect_app.py"
)
endlocal
