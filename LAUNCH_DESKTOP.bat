@echo off
title Triad Studio Desktop
cd /d "%~dp0"

powershell -NoProfile -Command "try { $c = New-Object Net.Sockets.TcpClient('127.0.0.1',8088); $c.Close(); exit 0 } catch { exit 1 }"
if errorlevel 1 (
  start "Triad Backend" /min python "%~dp0app.py"
  timeout /t 2 /nobreak >nul
)

set "EL_EXE=%~dp0desktop\node_modules\electron\dist\electron.exe"
if not exist "%EL_EXE%" goto install_electron
start "" "%EL_EXE%" --disable-gpu "%~dp0desktop"
exit /b 0

:install_electron
echo Installing Electron desktop wrapper - first run only...
cd /d "%~dp0desktop"
call npm.cmd install --no-audit --no-fund
node node_modules\electron\install.js
start "" "%EL_EXE%" --disable-gpu "%~dp0desktop"
exit /b 0
