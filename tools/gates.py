"""Local gates: ruff, strict mypy, pytest. Zero CI cost -- run before pushing.

Usage: python tools/gates.py
Exits nonzero on the first failing gate.
"""

from __future__ import annotations

import subprocess
import sys

GATES: tuple[tuple[str, ...], ...] = (
    (sys.executable, "-m", "ruff", "check", "src", "tests"),
    (sys.executable, "-m", "mypy", "src/sherlock", "tests"),
    (sys.executable, "-m", "pytest", "-q"),
)


def main() -> int:
    for gate in GATES:
        label = " ".join(gate[1:])
        print(f"=== {label} ===")
        result = subprocess.run(gate)
        if result.returncode != 0:
            print(f"GATE FAILED: {label}")
            return result.returncode
    print("ALL GATES PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
