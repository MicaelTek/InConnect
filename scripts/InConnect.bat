@echo off
setlocal
for %%I in ("%~dp0..") do set "ROOT_DIR=%%~fI"
if exist "%ROOT_DIR%\.venv\Scripts\pythonw.exe" (
    start "" "%ROOT_DIR%\.venv\Scripts\pythonw.exe" "%ROOT_DIR%\inconnect_app.py"
) else (
    start "" "%ROOT_DIR%\.venv\Scripts\python.exe" "%ROOT_DIR%\inconnect_app.py"
)
endlocal
