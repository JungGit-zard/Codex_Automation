#!/usr/bin/env python3
"""Click a visible reply textbox directly, expose the publish button, then publish/confirm."""
import subprocess
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent


if __name__ == "__main__":
    subprocess.run([sys.executable, str(HERE / "source_google_review_cdp_automation.py"), "--click-visible-publish"], cwd=str(HERE), check=True)
