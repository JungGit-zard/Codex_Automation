@echo off
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
for %%F in (08_*.py) do (
  python "%%~fF"
  exit /b %%ERRORLEVEL%%
)
exit /b 1
