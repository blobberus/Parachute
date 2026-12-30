@echo off
title Install Parachute
if not exist "%~dp0install.ps1" (
  echo Please extract the ZIP first: right-click it, choose Extract All, then run this again.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
if not defined PARACHUTE_QUIET pause
