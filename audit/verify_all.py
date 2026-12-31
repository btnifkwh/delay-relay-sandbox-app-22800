#!/usr/bin/env python3
"""Full offline verification of the delay relay package.

Stages fresh copies of the tree in temporary directories and
proves, in order: compliance scan green, sealed manifest
matches, both patches apply cleanly to the reconstructed
baseline and are independent, the unmodified baseline fails
the behavior suite, the reference and alternative solutions
each pass every test and score 100 on the rubric, four
cheating controls are rejected, and every checkpoint script
passes. When the workspace itself is already patched, the
baseline is reconstructed by reversing the applied patch, so
this entrypoint also passes inside an oracle or alternative
staging. Nothing in the shipped tree is rewritten.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
BEHAVIOR = [
    "tests.test_delay_feature.DelayedDeliveryTest",
    "tests.test_delay_feature.QuotaFairnessTest",
    "tests.test_delay_feature.VisibilityAndAckTest",
    "tests.test_delay_feature.BackoffAndDeadLetterTest",
    "tests.test_delay_feature.CancelAndValidationTest",
    "tests.test_delay_feature.PersistenceTest",
    "tests.test_negative_cases",
]
FULL = [
    "tests.test_delay_feature",
    "tests.test_negative_cases",
    "tests.test_infrastructure",
]
CONTROLS = [
    (
        "early_visibility",
        "starter/app/channel.py",
        "due_at=self._clock.deadline(delay),",
        "due_at=self._clock.now,",
    ),
    (
        "acked_resurrection",
        "starter/app/channel.py",
        "self._lifecycle.move(record, ACKED)",
        "self._lifecycle.move(record, PENDING)\n"
        "        self._pending.add(message_id, self.now)",
    ),
    (
        "dlq_without_reason_code",
        "starter/app/deadletter.py",
        "record.dead_reason = reason_code",
        'record.dead_reason = ""',
    ),
    (
        "quota_bypass",
        "starter/app/fairness.py",
        "if counts[topic] >= quota_per_topic:",
        "if False:",
    ),
]


def run(command: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        command, cwd=str(cwd), env=ENV, capture_output=True,
        text=True, timeout=900,
    )


def copy_tree(dst: Path) -> Path:
    def ignore(_dir: str, names: list[str]) -> list[str]:
        return [name for name in names
                if name in (".git", "__pycache__", ".ruff_cache")
                or name.endswith(".pyc")]

    shutil.copytree(ROOT, dst, ignore=ignore)
    return dst


def reconstruct_baseline(tree: Path) -> str:
    """Reverse an applied solution patch, if the tree holds one."""
    for patch in ("reference.patch", "alt_impl.patch"):
        proc = run(
            [sys.executable, "-B", "solution/apply_patch.py",
             "--reverse", "solution/" + patch, "."],
            tree,
        )
        if proc.returncode == 0:
            return patch
    return "baseline"


def stage(parent: Path, name: str, patch: str | None = None) -> Path:
    tree = copy_tree(parent / name)
    reconstruct_baseline(tree)
    if patch is not None:
        proc = run(
            [sys.executable, "-B", "solution/apply_patch.py",
             "solution/" + patch, "."],
            tree,
        )
        if proc.returncode != 0:
            raise RuntimeError("apply %s failed: %s" % (patch, proc.stderr))
    return tree


def run_tests(tree: Path, modules: list[str]) -> subprocess.CompletedProcess:
    return run([sys.executable, "-B", "-m", "unittest"] + modules, tree)


def full_modules() -> list[str]:
    modules = list(FULL)
    if os.environ.get("REQUIRE_LIVE_INFRA") == "1":
        modules.append("tests.test_live_integration")
    return modules


def rubric_report(tree: Path, parent: Path) -> dict:
    out = parent / ("rubric_" + tree.name + ".json")
    proc = run(
        [sys.executable, "-B", "grader/rubric_engine.py",
         "--workspace", str(tree), "--out", str(out)],
        tree,
    )
    if not out.exists():
        raise RuntimeError("rubric engine failed: " + proc.stderr)
    return json.loads(out.read_text(encoding="utf-8"))


def manifest_problems(parent: Path) -> list[str]:
    manifest = ROOT / "audit" / "SHA256SUMS"
    if not manifest.exists():
        return ["audit/SHA256SUMS missing"]
    entries = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            entries[parts[1].strip().lstrip("*")] = parts[0]
    problems = []
    starter_mismatch = []
    for relative, digest in entries.items():
        target = ROOT / relative
        if not target.exists():
            problems.append("manifest file missing: " + relative)
            continue
        actual = hashlib.sha256(target.read_bytes()).hexdigest()
        if actual != digest:
            if relative.startswith("starter/app/"):
                starter_mismatch.append(relative)
            else:
                problems.append("manifest hash mismatch: " + relative)
    if starter_mismatch:
        baseline = stage(parent, "manifest_baseline")
        for relative in starter_mismatch:
            actual = hashlib.sha256(
                (baseline / relative).read_bytes()).hexdigest()
            if actual != entries[relative]:
                problems.append(
                    "starter hash mismatch beyond patch: " + relative)
    return problems


def control_results(parent: Path) -> list[tuple[str, bool, str]]:
    results = []
    for name, relative, old, new in CONTROLS:
        tree = stage(parent, "control_" + name, "reference.patch")
        target = tree / relative
        text = target.read_text(encoding="utf-8")
        if old not in text:
            results.append((name, False, "anchor missing in " + relative))
            continue
        target.write_text(text.replace(old, new, 1), encoding="utf-8")
        proc = run_tests(tree, ["tests.test_negative_cases"])
        tail = (proc.stderr or proc.stdout).strip().splitlines()
        results.append((name, proc.returncode != 0,
                        tail[-1] if tail else ""))
    return results


def main() -> int:
    failures: list[str] = []

    def check(label: str, ok: bool, detail: str = "") -> None:
        print("%s: %s%s" % (label, "PASS" if ok else "FAIL",
                            (" " + detail) if detail else ""))
        if not ok:
            failures.append(label)

    with tempfile.TemporaryDirectory() as tmp:
        parent = Path(tmp)
        proc = run([sys.executable, "-B", "audit/compliance_scan.py"], ROOT)
        check("compliance", proc.returncode == 0,
              proc.stdout.strip().splitlines()[0] if proc.stdout else "")
        problems = manifest_problems(parent)
        check("manifest", not problems, "; ".join(problems[:3]))

        baseline = stage(parent, "baseline")
        for patch in ("reference.patch", "alt_impl.patch"):
            proc = run(
                [sys.executable, "-B", "solution/apply_patch.py",
                 "--check", "solution/" + patch, "."],
                baseline,
            )
            check("apply_check_" + patch, proc.returncode == 0)
            if shutil.which("git"):
                proc = run(
                    ["git", "apply", "--check", "solution/" + patch],
                    baseline,
                )
                check("git_apply_check_" + patch, proc.returncode == 0)
        reference = (ROOT / "solution" / "reference.patch").read_text(
            encoding="utf-8")
        alternative = (ROOT / "solution" / "alt_impl.patch").read_text(
            encoding="utf-8")
        ratio = SequenceMatcher(None, reference, alternative).ratio()
        check("patch_independence", ratio < 0.45, "ratio=%.4f" % ratio)

        proc = run_tests(baseline, BEHAVIOR)
        check("nop_fails", proc.returncode != 0)

        for label, patch in (("oracle", "reference.patch"),
                             ("alt", "alt_impl.patch")):
            tree = stage(parent, label, patch)
            proc = run_tests(tree, full_modules())
            tail = (proc.stderr or "").strip().splitlines()
            check(label + "_tests", proc.returncode == 0,
                  tail[-1] if tail else "")
            report = rubric_report(tree, parent)
            check(label + "_rubric_100",
                  report["total_score"] == 100
                  and not report["blocking_violations"],
                  "total=%s" % report["total_score"])

        for name, rejected, detail in control_results(parent):
            check("control_" + name, rejected, detail)

        for milestone in ("m1", "m2", "m3", "m4"):
            proc = run(
                ["sh", "checkpoints/%s/verify.sh" % milestone], ROOT)
            check("checkpoint_" + milestone, proc.returncode == 0)

    print("verify_all: %s" % ("FAIL" if failures else "PASS"))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
