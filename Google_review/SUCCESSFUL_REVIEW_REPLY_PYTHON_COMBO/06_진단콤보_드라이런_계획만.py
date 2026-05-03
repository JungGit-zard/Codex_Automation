#!/usr/bin/env python3
"""Extract, diagnose, and plan replies without touching reply boxes."""
import subprocess
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent


if __name__ == "__main__":
    subprocess.run([sys.executable, str(HERE / "source_google_review_combo.py")], cwd=str(HERE), check=True)
