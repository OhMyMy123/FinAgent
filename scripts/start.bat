@echo off
setlocal
cd /d "%~dp0.."
title FinAgent Start
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
if errorlevel 1 (
  echo.
  echo 启动失败，详见 scripts\run\logs\
  pause
  exit /b 1
)
echo.
echo 服务已启动。关闭本窗口不会停止服务；请用 stop.bat 停止。
pause
