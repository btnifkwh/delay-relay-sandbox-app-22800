#!/bin/sh
# Single offline verification entrypoint. Exit 0 only when the
# baseline fails, both solutions pass at rubric 100, every cheating
# control is rejected, and the sealed manifest matches.
set -eu
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
python3 -B audit/verify_all.py
