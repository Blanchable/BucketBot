@echo off
setlocal enabledelayedexpansion

set "BOT_NAME=[Wallet Basket Bot]"
set "PROJECT_DIR=%~dp0"
cd /d "%PROJECT_DIR%"

echo.
echo ==========================================
echo   Wallet Basket Signal Bot - Launcher
echo ==========================================
echo.

:: ---- Detect Python ----
echo %BOT_NAME% Checking Python...

set "PYTHON_CMD="

py -3.11 --version >nul 2>&1
if !errorlevel! equ 0 (
    set "PYTHON_CMD=py -3.11"
    goto :found_python
)

py -3 --version >nul 2>&1
if !errorlevel! equ 0 (
    set "PYTHON_CMD=py -3"
    goto :found_python
)

python --version >nul 2>&1
if !errorlevel! equ 0 (
    set "PYTHON_CMD=python"
    goto :found_python
)

echo %BOT_NAME% ERROR: Python not found.
echo %BOT_NAME% Please install Python 3.11+ from https://www.python.org/downloads/
goto :error_exit

:found_python
for /f "tokens=*" %%v in ('!PYTHON_CMD! --version 2^>^&1') do echo %BOT_NAME% Found %%v
echo.

:: ---- Create venv if missing ----
if not exist ".venv\Scripts\python.exe" (
    echo %BOT_NAME% Creating virtual environment...
    !PYTHON_CMD! -m venv .venv
    if !errorlevel! neq 0 (
        echo %BOT_NAME% ERROR: Failed to create virtual environment.
        goto :error_exit
    )
    echo %BOT_NAME% Virtual environment created.
) else (
    echo %BOT_NAME% Virtual environment found.
)
echo.

set "VENV_PYTHON=.venv\Scripts\python.exe"
set "VENV_PIP=.venv\Scripts\pip.exe"

:: ---- Upgrade pip ----
echo %BOT_NAME% Upgrading pip, setuptools, wheel...
"%VENV_PYTHON%" -m pip install --upgrade pip setuptools wheel --quiet
echo.

:: ---- Install requirements ----
echo %BOT_NAME% Installing requirements...
"%VENV_PIP%" install -r requirements.txt --quiet
if !errorlevel! neq 0 (
    echo %BOT_NAME% ERROR: Failed to install requirements.
    goto :error_exit
)
echo %BOT_NAME% Requirements installed.
echo.

:: ---- Create folders ----
if not exist "data" mkdir data
if not exist "logs" mkdir logs
if not exist "exports" mkdir exports

:: ---- Create .env from example if missing ----
if not exist ".env" (
    if exist ".env.example" (
        echo %BOT_NAME% Creating .env from .env.example...
        copy ".env.example" ".env" >nul
    )
)

:: ---- Launch ----
echo %BOT_NAME% Launching control panel...
echo.
"%VENV_PYTHON%" -m app.main
if !errorlevel! neq 0 goto :error_exit

goto :end

:error_exit
echo.
echo %BOT_NAME% Startup failed. See errors above.
echo.
pause
exit /b 1

:end
endlocal
