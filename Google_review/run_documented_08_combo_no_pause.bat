@echo off
cd /d "%~dp0SUCCESSFUL_REVIEW_REPLY_PYTHON_COMBO"
set PYTHONIOENCODING=utf-8
for %%F in (08_*.bat) do (
  call "%%~fF"
  exit /b %%ERRORLEVEL%%
)
exit /b 1
