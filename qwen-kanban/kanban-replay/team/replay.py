"""Replay the two QA scripts with one immutable application snapshot."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
WANTED = r"BEHAVIOR C3 · expected 'раз\nтри' · observed 'раз\nдва\nтри'"


def run(script, code, message):
    with tempfile.TemporaryDirectory() as work:
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / script)],
            cwd=work, env={**os.environ, "QWEN_QA_CASE": "C3"},
            capture_output=True, encoding="utf-8", timeout=30,
        )
    print(script, result.stdout.strip(), sep="   ")
    if result.returncode != code or message not in result.stdout.splitlines():
        raise SystemExit(f"Unexpected result (exit {result.returncode})\n{result.stderr}")


if __name__ == "__main__":
    run("qa_1.py", 1, WANTED)
    run("qa_2.py", 0, "PASS C3")
