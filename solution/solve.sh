#!/bin/sh
# Apply the reference solution to starter/app using only the
# Python standard library. Run from a full package checkout;
# the compose solve service runs the live workload instead and
# never mounts this directory.
set -eu
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
python3 -B solution/apply_patch.py solution/reference.patch .
echo "reference solution applied to starter/app"
