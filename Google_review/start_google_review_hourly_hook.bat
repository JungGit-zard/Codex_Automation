@echo off
cd /d "%~dp0"
start "Google Review Hourly Hook" /min powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0google_review_hourly_hook.ps1"
