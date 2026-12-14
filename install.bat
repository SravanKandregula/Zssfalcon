@echo off
setlocal EnableExtensions

if "%ZSSFALCON_VENV_DIR%"=="" set "ZSSFALCON_VENV_DIR=%USERPROFILE%\.zssfalcon-venv"
if "%ZSSFALCON_PACKAGE_URL%"=="" set "ZSSFALCON_PACKAGE_URL=https://github.com/SravanKandregula/Zssfalcon/archive/refs/heads/main.zip"

echo Installing ZSSFALCON...

set "PY_CMD="
python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>&1
if %ERRORLEVEL%==0 (
    set "PY_CMD=python"
) else (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>&1
    if %ERRORLEVEL%==0 set "PY_CMD=py -3"
)

if "%PY_CMD%"=="" (
    echo Error: Python 3.9 or newer is required. Install Python from https://www.python.org/downloads/ and check "Add Python to PATH".
    exit /b 1
)

if not exist "%ZSSFALCON_VENV_DIR%\Scripts\python.exe" (
    echo Creating virtual environment at "%ZSSFALCON_VENV_DIR%"...
    %PY_CMD% -m venv "%ZSSFALCON_VENV_DIR%"
    if errorlevel 1 (
        echo Failed to create virtual environment.
        exit /b 1
    )
)

echo Installing ZSSFALCON package...
"%ZSSFALCON_VENV_DIR%\Scripts\python.exe" -m pip install --upgrade pip >nul 2>&1
"%ZSSFALCON_VENV_DIR%\Scripts\python.exe" -m pip install --upgrade "%ZSSFALCON_PACKAGE_URL%"
if errorlevel 1 (
    echo Failed to install ZSSFALCON.
    exit /b 1
)

echo Adding "%ZSSFALCON_VENV_DIR%\Scripts" to User PATH...
powershell -NoProfile -Command "$p = [Environment]::GetEnvironmentVariable('Path','User'); if ($null -eq $p) { $p = '' }; $s = '%ZSSFALCON_VENV_DIR%\Scripts'; if ($p -notlike ('*' + $s + '*')) { $new = (($p.TrimEnd(';') + ';' + $s).TrimStart(';')); [Environment]::SetEnvironmentVariable('Path', $new, 'User') }"

echo.
echo ZSSFALCON installed successfully!
echo Close and reopen Command Prompt, then run:
echo   zssfalcon setup
echo   zssfalcon
echo.
echo Or run immediately in this window:
echo   "%ZSSFALCON_VENV_DIR%\Scripts\zssfalcon.exe" setup
endlocal
