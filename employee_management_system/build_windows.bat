
@echo off
setlocal
cd /d "%~dp0"

title Employee Management System - Builder

set "PYTHON=C:\Users\USER\anaconda3\envs\shaddy\python.exe"

echo Checking Python installation...
if not exist "%PYTHON%" (
    echo Python installation not found.
    pause
    exit /b 1
)

echo Installing build requirements...
"%PYTHON%" -m pip install --upgrade pip
if errorlevel 1 goto failed

"%PYTHON%" -m pip install -r requirements.txt
if errorlevel 1 goto failed

"%PYTHON%" -m pip install pyinstaller pywebview
if errorlevel 1 goto failed

echo Building desktop application...

"%PYTHON%" -m PyInstaller --noconfirm --clean --windowed --onedir ^
 --name EmployeeManagementSystem ^
 --collect-all webview ^
 --hidden-import webview.platforms.edgechromium ^
 --distpath build_output\dist ^
 --workpath build_output\work ^
 desktop_launcher.py

if errorlevel 1 goto failed

if exist employee_records.db copy /Y employee_records.db build_output\dist\EmployeeManagementSystem\employee_records.db

if exist uploads xcopy uploads build_output\dist\EmployeeManagementSystem\uploads\ /E /I /Y

echo.
echo BUILD COMPLETED SUCCESSFULLY!
pause
exit /b 0

:failed
echo.
echo BUILD FAILED. Please send a screenshot.
pause
exit /b 1

