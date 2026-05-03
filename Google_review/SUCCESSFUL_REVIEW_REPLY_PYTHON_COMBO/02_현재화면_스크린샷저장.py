#!/usr/bin/env python3
"""Capture the current CDP review-console screen for visual verification."""
import subprocess
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent


if __name__ == "__main__":
    subprocess.run([sys.executable, str(HERE / "source_google_review_cdp_automation.py"), "--screenshot"], cwd=str(HERE), check=True)
