#!/usr/bin/env python3
"""Run the proven first-response diagnostics before trying any new approach."""
import subprocess
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent


def run(script_name):
    script = HERE / script_name
    print(f"\n=== RUN {script.name} ===", flush=True)
    subprocess.run([sys.executable, str(script)], cwd=str(HERE), check=False)


def main():
    run("01_Chrome_CDP_리뷰페이지_열기.py")
    run("02_현재화면_스크린샷저장.py")
    run("03_화면좌표기반_리뷰텍스트_검열.py")
    print("\n문제가 발생하면 위 3개 결과를 먼저 보고, 새 방식보다 성공했던 동작 단위를 우선 사용한다.")


if __name__ == "__main__":
    main()
