@echo off
cd /d "%~dp0"
schtasks /Create /TN "Google Review Reply Automation" /SC HOURLY /MO 1 /TR "%~dp0run_documented_08_combo_no_pause.bat" /F
pause
