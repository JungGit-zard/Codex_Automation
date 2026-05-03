#!/usr/bin/env python3
"""Inspect visible review text nodes by screen coordinates."""
import subprocess
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent


if __name__ == "__main__":
    subprocess.run([sys.executable, str(HERE / "source_inspect_visible_text_nodes.py")], cwd=str(HERE), check=True)
