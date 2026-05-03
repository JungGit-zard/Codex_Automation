@echo off
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
for %%F in (08_*.bat) do (
  call "%%~fF" >> "%~dp0..\google_review_hourly_task.log" 2>&1
  exit /b %%ERRORLEVEL%%
)
exit /b 1
