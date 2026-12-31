#!/usr/bin/env python3
"""State sensitive verification of the current workspace tree.

This is the compose verify entry point. It runs the behavior,
negative, infrastructure, and live integration suites against
the tree exactly as it stands, with no staging and no
patching, so an untouched baseline exits nonzero and a
repaired tree exits zero. In the compose stack the live suite
also exercises real Postgres, real Redis, and the API service
over TCP.
"""

from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main() -> int:
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    command = [
        sys.executable, "-B", "-m", "unittest",
        "tests.test_delay_feature",
        "tests.test_negative_cases",
        "tests.test_infrastructure",
        "tests.test_live_integration",
    ]
    proc = subprocess.run(command, cwd=ROOT)
    print("live_verify: %s" % ("PASS" if proc.returncode == 0 else "FAIL"))
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
