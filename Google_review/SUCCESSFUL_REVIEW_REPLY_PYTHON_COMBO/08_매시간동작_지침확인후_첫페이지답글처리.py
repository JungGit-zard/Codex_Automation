#!/usr/bin/env python3
"""Hourly entrypoint.

Do not branch into manual situation checks here. The hourly automation must run
the single combo program, which reads the guidance files, reloads the review
page, screenshots, detects empty reply blocks, clicks them directly, verifies
the blue publish button, posts, and verifies completion.
"""
import subprocess
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent


if __name__ == "__main__":
    subprocess.run(
        [sys.executable, str(HERE / "09_hourly_review_reply_combo.py"), "--publish"],
        cwd=str(HERE),
        check=True,
    )
