#!/usr/bin/env python3
"""Run the whole chapter-six pipeline: fetch, analyse, build, check."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
STEPS = [("fetch the imagery", [sys.executable, "fetch.py"]),
         ("measure and build the payload", [sys.executable, "analyse.py"]),
         ("assemble the page", [sys.executable, "build_page.py"]),
         ("unit checks and controls", [sys.executable, "test_hilsa.py"])]

if __name__ == "__main__":
    for name, cmd in STEPS:
        print(f"\n=== {name} ===", flush=True)
        r = subprocess.run(cmd, cwd=HERE)
        if r.returncode:
            print(f"FAILED at: {name} (exit {r.returncode})")
            sys.exit(r.returncode)
    print("\nAll stages completed. Page checks: node tools/hilsa/verify_page.cjs")
