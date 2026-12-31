#!/bin/sh
# Apply a solution to starter/app using only the Python
# standard library. The default is the reference solution;
# ALT=1 selects the alternative implementation. Run from a
# full package checkout; the compose solve service runs the
# live workload instead and never mounts this directory.
set -eu
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
if [ "${ALT:-0}" = "1" ]; then
  python3 -B solution/apply_patch.py solution/alt_impl.patch .
  echo "alternative solution applied to starter/app"
else
  python3 -B solution/apply_patch.py solution/reference.patch .
  echo "reference solution applied to starter/app"
fi
