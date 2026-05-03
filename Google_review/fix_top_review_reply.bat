@echo off
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
python fix_top_review_reply.py
pause
