@echo off
title Triad + Leo + Celtic Studio Workbench Desktop
cd /d "%~dp0"

REM Start Python workbench backend if port 8088 is not already listening
powershell -NoProfile -Command "try { $c = New-Object Net.Sockets.TcpClient('127.0.0.1',8088); $c.Close(); exit 0 } catch { exit 1 }"
if errorlevel 1 (
  start "Triad Backend :8088" /min python "%~dp0app.py"
  timeout /t 2 /nobreak >nul
)

REM Launch electron.exe directly (avoids .cmd shim hangs) with GPU disabled for Intel HD stability
set "EL_EXE=%~dp0desktop\node_modules\electron\dist\electron.exe"
if not exist "%EL_EXE%" (
  echo Installing Electron desktop wrapper (first run only)...
  cd /d "%~dp0desktop"
  call npm.cmd install
)
start "" "%EL_EXE%" --disable-gpu "%~dp0desktop"
exit /b 0
