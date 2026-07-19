@echo off
setlocal
cd /d "%~dp0.."
title FinAgent Stop
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop.ps1"
if errorlevel 1 (
  echo.
  echo 停止未完全成功，窗口保持打开便于查看日志。
  pause
  exit /b 1
)
REM 成功时不 pause，窗口随脚本结束自动关闭
exit /b 0
