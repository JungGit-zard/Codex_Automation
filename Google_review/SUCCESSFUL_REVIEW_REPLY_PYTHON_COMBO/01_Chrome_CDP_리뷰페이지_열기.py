#!/usr/bin/env python3
"""Open Chrome CDP and load the Google Play Console reviews page."""
import subprocess
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent


if __name__ == "__main__":
    subprocess.run([sys.executable, str(HERE / "source_google_review_cdp_automation.py"), "--launch-only"], cwd=str(HERE), check=True)
