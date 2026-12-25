@echo off
title Fast Download Manager
cd /d "%~dp0"
where pythonw >nul 2>nul
if %errorlevel%==0 (
  start "" pythonw FastDownloadManager.py
) else (
  echo Python nahi mila. Pehle python.org se Python install karo, "Add to PATH" tick karke.
  pause
)
