@echo off
where pythonw.exe >nul 2>nul
if not errorlevel 1 (
    start "" pythonw.exe "%~dp0neware_batch_gui.py" --recursive
    exit /b
)
where pyw.exe >nul 2>nul
if not errorlevel 1 (
    start "" pyw.exe -3 "%~dp0neware_batch_gui.py" --recursive
    exit /b
)
echo Python was not found. Install Python for Windows with Tcl/Tk support.
pause
