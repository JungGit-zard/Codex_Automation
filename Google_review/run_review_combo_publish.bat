@echo off
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
python google_review_combo.py --publish
pause
