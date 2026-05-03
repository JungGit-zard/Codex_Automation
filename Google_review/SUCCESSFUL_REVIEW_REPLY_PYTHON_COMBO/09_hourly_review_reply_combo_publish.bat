@echo off
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
python 09_hourly_review_reply_combo.py --publish
pause
