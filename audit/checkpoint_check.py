#!/usr/bin/env python3
"""Per milestone static checks for the checkpoint scripts."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

EXPECTATIONS = {
    "m1": [
        "starter/app/records.py",
        "starter/app/config.py",
        "starter/app/validation.py",
        "starter/app/clock.py",
        "environment/seed_messages.json",
        "environment/db/init/01_schema.sql",
    ],
    "m2": [
        "starter/app/scheduler.py",
        "starter/app/fairness.py",
        "starter/app/deadletter.py",
        "starter/app/store.py",
        "starter/app/lifecycle.py",
        "starter/app/channel.py",
    ],
    "m3": [
        "service/relay_service/pg_store.py",
        "service/relay_service/cache_store.py",
        "service/relay_service/http_service.py",
        "service/relay_service/core.py",
        "Dockerfile",
        "docker-compose.yml",
        "requirements.lock",
    ],
    "m4": [
        "solution/reference.patch",
        "solution/alt_impl.patch",
        "solution/apply_patch.py",
        "audit/live_verify.py",
        "audit/verify_all.py",
        "spdx_inventory.json",
        "tests/test_live_integration.py",
    ],
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("milestone")
    parser.add_argument("--out-dir", default="")
    args = parser.parse_args(argv)
    expected = EXPECTATIONS.get(args.milestone)
    if expected is None:
        print("unknown milestone: " + args.milestone, file=sys.stderr)
        return 2
    missing = [rel for rel in expected if not (ROOT / rel).exists()]
    dag = json.loads((ROOT / "milestones" / "DAG.json").read_text(
        encoding="utf-8"))
    known = {row["id"] for row in dag["milestones"]}
    if args.milestone not in known:
        missing.append("milestones/DAG.json entry " + args.milestone)
    lines = ["checkpoint %s: %s" % (args.milestone,
                                     "FAIL" if missing else "PASS")]
    lines += ["missing: " + rel for rel in missing]
    text = "\n".join(lines) + "\n"
    if args.out_dir:
        out = Path(args.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / ("checkpoint_%s.txt" % args.milestone)).write_text(
            text, encoding="utf-8")
    sys.stdout.write(text)
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
