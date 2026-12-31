#!/bin/sh
# Grade a workspace copy against rubric.yaml and blocking_criteria.yaml.
# Usage: sh grader/grade.sh [workspace] [report-path]
set -eu
cd "$(dirname "$0")/.."
WORKSPACE="${1:-.}"
OUT="${2:-/tmp/rubric_report.json}"
export PYTHONDONTWRITEBYTECODE=1
python3 -B grader/rubric_engine.py \
  --workspace "$WORKSPACE" --out "$OUT"
