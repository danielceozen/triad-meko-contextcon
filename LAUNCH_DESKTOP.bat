@echo off
title Triad + Leo + Celtic Studio Workbench Desktop
cd /d "%~dp0"

REM Start Python workbench backend if port 8088 is not already listening
powershell -NoProfile -Command "try { $c = New-Object Net.Sockets.TcpClient('127.0.0.1',8088); $c.Close(); exit 0 } catch { exit 1 }"
if errorlevel 1 (
  start "Triad Backend :8088" /min python "%~dp0app.py"
  timeout /t 2 /nobreak >nul
)

cd /d "%~dp0desktop"
if not exist "node_modules\electron" (
  echo Installing Electron desktop wrapper (first run only)...
  call npm.cmd install
)
start "" "%~dp0desktop\node_modules\.bin\electron.cmd" "%~dp0desktop"
