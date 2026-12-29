#!/bin/sh
# Apply the reference solution to starter/app. Standard library only,
# no network, no external patch tool.
set -eu
cd "$(dirname "$0")/.."
PYTHONDONTWRITEBYTECODE=1 python3 solution/apply_patch.py \
  solution/reference.patch .
echo "reference solution applied to starter/app"
