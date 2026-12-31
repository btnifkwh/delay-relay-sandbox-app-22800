#!/usr/bin/env python3
"""Static compliance scan for the delay relay package.

Checks starter depth, duplicate lines and files, orphan
modules, banned punctuation, fake trial scripts, host trial
evidence, container leaks, SPDX licensing, rubric shape, and
version consistency.
With --out-dir the report is written there instead of stdout
only, so checkpoint runs never rewrite sealed files.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BANNED = ["\u2014", "\u2013", "\u2022", "\u2192"]
TEXT_SUFFIXES = {".py", ".md", ".yaml", ".yml", ".txt", ".json",
                 ".sh", ".sql", ".lock", ".toml"}
HOST_EVIDENCE = (
    "audit/live_compose_proof.txt",
    "audit/model_trial_diff.patch",
    "audit/model_trial_log.jsonl",
    "audit/model_trial_report.md",
    "milestones/trace.jsonl",
)


def shipped_files() -> list[Path]:
    files = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        if ".git" in path.parts or "__pycache__" in path.parts:
            continue
        if path.suffix == ".pyc":
            continue
        files.append(path)
    return files


def starter_stats() -> tuple[int, int, float]:
    app_dir = ROOT / "starter" / "app"
    modules = [path for path in sorted(app_dir.glob("*.py"))
               if path.name not in ("__init__.py", "__main__.py")]
    total_bytes = sum(path.stat().st_size for path in modules)
    lines: list[str] = []
    for path in modules:
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped:
                lines.append(stripped)
    counts = Counter(lines)
    duplicated = sum(count - 1 for count in counts.values() if count > 1)
    rate = duplicated / len(lines) if lines else 0.0
    return len(modules), total_bytes, rate


def orphan_modules() -> list[str]:
    app_dir = ROOT / "starter" / "app"
    imported: set[str] = set()
    for path in app_dir.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if module.startswith("app."):
                    imported.add(module.split(".")[1])
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("app."):
                        imported.add(alias.name.split(".")[1])
    orphans = []
    for path in sorted(app_dir.glob("*.py")):
        if path.name in ("__init__.py", "__main__.py", "channel.py"):
            continue
        if path.stem not in imported:
            orphans.append(path.name)
    return orphans


def scan() -> tuple[list[str], dict[str, object]]:
    problems: list[str] = []
    files = shipped_files()
    modules, total_bytes, dup_rate = starter_stats()
    if modules < 10:
        problems.append("starter modules below 10: %d" % modules)
    if total_bytes < 45000:
        problems.append("starter bytes below 45000: %d" % total_bytes)
    if dup_rate > 0.20:
        problems.append("duplicate line rate above 0.20: %.4f" % dup_rate)
    orphans = orphan_modules()
    if orphans:
        problems.append("orphan modules: " + ",".join(orphans))
    seen: dict[str, str] = {}
    for path in files:
        relative = path.relative_to(ROOT).as_posix()
        if path.name == "model_trial.py":
            problems.append("fake trial script: " + relative)
        if path.name == ".gitignore":
            problems.append("gitignore must not ship in the package")
        if path.suffix == ".py":
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest in seen:
                problems.append("duplicate code file: " + relative)
            seen[digest] = relative
        if path.suffix in TEXT_SUFFIXES or path.name in (
                "Dockerfile", "LICENSE"):
            text = path.read_text(encoding="utf-8", errors="ignore")
            for char in BANNED:
                if char in text:
                    problems.append(
                        "banned punctuation U+%04X in %s"
                        % (ord(char), relative))
            if re.search(r"^- \*\*[^*]+\*\*:", text, re.MULTILINE):
                problems.append("bold label bullet in " + relative)
            bare = r"\b" + "requ" + "ests" + r"\b"
            if re.search(bare, text):
                problems.append("bare http client word in " + relative)
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    for banned in ("tests/", "solution/", "checkpoints/", "audit/",
                   "verifier/", "verification/"):
        if banned in dockerfile:
            problems.append("dockerfile references " + banned)
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    if "network_mode: none" in compose:
        problems.append("compose still uses network_mode none")
    solve_block = compose.split("  solve:")[1].split("  verify:")[0]
    for banned in ("./solution", "./tests", "./audit", "./grader",
                   "./checkpoints"):
        if banned in solve_block:
            problems.append("solve mounts " + banned)
    inventory = json.loads(
        (ROOT / "spdx_inventory.json").read_text(encoding="utf-8"))
    for pkg in inventory["packages"]:
        license_id = str(pkg.get("licenseConcluded", ""))
        if any(tag in license_id for tag in ("GPL", "AGPL", "LGPL")):
            problems.append("copyleft license in SPDX: " + license_id)
    for doc in ("instruction.md", "README.md", "task.yaml",
                "LICENSE_AND_PROVENANCE.md"):
        if "3.0.0" not in (ROOT / doc).read_text(encoding="utf-8"):
            problems.append("version 3.0.0 missing in " + doc)
    evidence_present = 0
    for relative in HOST_EVIDENCE:
        target = ROOT / relative
        if target.is_file() and target.stat().st_size > 0:
            evidence_present += 1
        else:
            problems.append("host evidence missing: " + relative)
    summary = {
        "files_scanned": len(files),
        "host_evidence": evidence_present,
        "host_evidence_total": len(HOST_EVIDENCE),
        "src_files": modules,
        "src_bytes": total_bytes,
        "duplicate_line_rate": round(dup_rate, 4),
        "orphan_modules": len(orphans),
        "problems": problems,
    }
    return problems, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="")
    args = parser.parse_args(argv)
    problems, summary = scan()
    lines = [
        "compliance scan: %s" % ("FAIL" if problems else "PASS"),
        "files_scanned=%d" % summary["files_scanned"],
        "src_files=%d src_bytes=%d duplicate_line_rate=%.4f"
        % (summary["src_files"], summary["src_bytes"],
           summary["duplicate_line_rate"]),
        "orphan_modules=%d" % summary["orphan_modules"],
        "host_evidence=%d/%d" % (summary["host_evidence"],
                                 summary["host_evidence_total"]),
    ]
    lines += ["problem: " + problem for problem in problems]
    text = "\n".join(lines) + "\n"
    if args.out_dir:
        out = Path(args.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "compliance_scan.txt").write_text(text, encoding="utf-8")
        (out / "compliance_summary.json").write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
    sys.stdout.write(text)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
