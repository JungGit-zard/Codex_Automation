#!/usr/bin/env python3
"""Run the diagnosis combo with publish enabled, guarded by quality gates."""
import subprocess
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent


if __name__ == "__main__":
    subprocess.run([sys.executable, str(HERE / "source_google_review_combo.py"), "--publish"], cwd=str(HERE), check=True)
