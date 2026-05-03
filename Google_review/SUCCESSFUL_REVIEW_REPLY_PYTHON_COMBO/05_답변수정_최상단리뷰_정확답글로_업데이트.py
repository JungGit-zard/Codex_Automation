#!/usr/bin/env python3
"""Run the proven top-review reply-edit flow using textarea focus and update."""
import subprocess
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent


if __name__ == "__main__":
    subprocess.run([sys.executable, str(HERE / "source_fix_top_review_reply.py")], cwd=str(HERE), check=True)
