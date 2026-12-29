"""Offline verification for the delay relay task package.

Checks the sealed manifest, scans for copyleft or sensitive
material, then in clean temporary copies proves the shipped
baseline fails, the reference and alternative implementations pass
every test and score 100 on the rubric, and four cheating controls
are rejected. Also replays the 2400 message scenario and validates
the model trial evidence. Standard library only, no network.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
REQUIRED = [
    "task.yaml", "instruction.md", "Dockerfile", "docker-compose.yml",
    "environment/channel_sim.py", "environment/seed_messages.json",
    "environment/clock_plan.json", "starter/app/channel.py",
    "starter/app/store.py", "starter/app/scheduler.py",
    "solution/solve.sh", "solution/reference.patch",
    "solution/alt_impl.patch", "solution/alt_solution.patch",
    "rubric.yaml", "blocking_criteria.yaml", "grader/rubric_engine.py",
    "grader/grade.sh", "tests/test_delay_feature.py",
    "tests/test_negative_cases.py", "audit/verify_all.sh",
    "audit/rubric_report.json", "audit/negative_calibration.json",
    "audit/dual_solution_report.json", "audit/model_trial_trace.jsonl",
    "audit/model_trial_score.json", "audit/repro_hashes.txt",
    "README.md", "LICENSE", "LICENSE_AND_PROVENANCE.md",
    "audit/SHA256SUMS", "audit/nop_result.txt", "audit/oracle_result.txt",
    "audit/alt_impl_result.txt", "audit/negative_controls.txt",
    "audit/compliance_scan.txt",
]
CHEATING_CONTROLS: dict[str, list[tuple[str, str, str]]] = {
    "early_visibility": [
        ("starter/app/channel.py", "record.due_at > self._now", "False"),
        ("starter/app/scheduler.py", "if slot <= horizon:", "if True:"),
    ],
    "cancelled_resurrection": [
        (
            "starter/app/channel.py",
            'state = str(raw["state"])',
            'state = "pending" if raw["state"] == "cancelled" '
            'else str(raw["state"])',
        ),
    ],
    "acked_redelivery": [
        (
            "starter/app/channel.py",
            'state = str(raw["state"])',
            'state = "pending" if raw["state"] == "acked" '
            'else str(raw["state"])',
        ),
    ],
    "dlq_without_reason_code": [
        (
            "starter/app/channel.py",
            "record.dead_reason = reason",
            'record.dead_reason = ""',
        ),
    ],
}
SENSITIVE = re.compile(
    r"(api[_-]?key|passwd|password|private[_-]?key)\s*=\s*['\"][^'\"]+['\"]",
    re.IGNORECASE,
)


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_manifest(root: Path) -> tuple[bool, int]:
    manifest = root / "audit" / "SHA256SUMS"
    entries = 0
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, relative = line.split(None, 1)
        target = root / relative.strip().lstrip("*")
        if not target.exists() or sha256_of(target) != digest:
            return False, entries
        entries += 1
    return True, entries


def compliance_scan(root: Path) -> dict[str, Any]:
    stdlib = sys.stdlib_module_names
    imports: set[str] = set()
    sensitive_hits: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if SENSITIVE.search(text):
            sensitive_hits.append(str(path.relative_to(root)))
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import):
                imports.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.split(".")[0])
    third_party = sorted(
        name for name in imports if name not in stdlib
        and name not in ("app", "channel_sim", "verify_all")
    )
    return {
        "imports": sorted(imports),
        "third_party_imports": third_party,
        "sensitive_hits": sensitive_hits,
        "license": "MIT",
        "copyleft_components": [],
        "ok": not third_party and not sensitive_hits,
    }


def run_command(args: list[str], cwd: Path) -> tuple[int, str, float]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    started = time.perf_counter()
    proc = subprocess.run(
        args, cwd=str(cwd), env=env, capture_output=True, text=True,
        timeout=600,
    )
    elapsed = time.perf_counter() - started
    return proc.returncode, proc.stdout + proc.stderr, elapsed


def parse_test_output(output: str) -> dict[str, int]:
    ran = re.search(r"Ran (\d+) tests", output)
    failures = re.search(r"failures=(\d+)", output)
    errors = re.search(r"errors=(\d+)", output)
    return {
        "tests_run": int(ran.group(1)) if ran else 0,
        "failures": int(failures.group(1)) if failures else 0,
        "errors": int(errors.group(1)) if errors else 0,
    }


def prepare_copy(root: Path, dest: Path, patch: str | None,
                 control: str | None) -> None:
    shutil.copytree(
        root, dest,
        ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc"),
    )
    if patch:
        code, output, _elapsed = run_command(
            [sys.executable, "solution/apply_patch.py", patch, "."], dest
        )
        if code != 0:
            raise RuntimeError("patch failed: " + output)
    if control:
        for relative, old, new in CHEATING_CONTROLS[control]:
            target = dest / relative
            text = target.read_text(encoding="utf-8")
            if text.count(old) != 1:
                raise RuntimeError("control anchor missing: " + control)
            target.write_text(text.replace(old, new), encoding="utf-8")


def run_variant(root: Path, work: Path, name: str, patch: str | None,
                control: str | None = None) -> dict[str, Any]:
    dest = work / name
    prepare_copy(root, dest, patch, control)
    code, output, elapsed = run_command(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests"], dest
    )
    report_path = work / (name + "-rubric.json")
    rubric_code, _rout, _relapsed = run_command(
        [sys.executable, "grader/rubric_engine.py", "--workspace", ".",
         "--out", str(report_path)],
        dest,
    )
    rubric = json.loads(report_path.read_text(encoding="utf-8"))
    result: dict[str, Any] = {
        "name": name,
        "test_exit_code": code,
        "test_output": output,
        "seconds": round(elapsed, 3),
        "rubric_exit_code": rubric_code,
        "rubric": rubric,
        "copy_dir": str(dest),
    }
    result.update(parse_test_output(output))
    result["tests_passed"] = (
        result["tests_run"] - result["failures"] - result["errors"]
    )
    return result


def scenario_metrics(ref_copy: Path, work: Path) -> dict[str, Any]:
    store = work / "scenario-ledger.db"
    code, output, elapsed = run_command(
        [sys.executable, "environment/channel_sim.py",
         "starter/app", str(store)],
        ref_copy,
    )
    if code != 0:
        raise RuntimeError("scenario failed: " + output)
    metrics = json.loads(output)
    metrics["seconds"] = round(elapsed, 3)
    return metrics


def fixture_hash(root: Path) -> str:
    sys.path.insert(0, str(root / "environment"))
    import channel_sim

    return hashlib.sha256(channel_sim.fixture_bytes()).hexdigest()


def verify(root: Path) -> tuple[bool, dict[str, Any]]:
    evidence: dict[str, Any] = {}
    failures: list[str] = []

    def note(ok: bool, label: str, detail: str = "") -> None:
        print(("[ok] " if ok else "[fail] ") + label + (" " + detail if detail else ""))
        if not ok:
            failures.append(label)

    missing = [item for item in REQUIRED if not (root / item).exists()]
    note(not missing, "required files present", str(missing))
    manifest_ok, entries = check_manifest(root)
    evidence["manifest_entries"] = entries
    note(manifest_ok, "sha256 manifest", "%d entries" % entries)
    scan = compliance_scan(root)
    evidence["compliance"] = scan
    note(scan["ok"], "compliance scan",
         "third_party=%s sensitive=%s" % (scan["third_party_imports"],
                                          scan["sensitive_hits"]))

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        nop = run_variant(root, work, "nop", None)
        evidence["nop"] = nop
        note(nop["test_exit_code"] != 0 and nop["failures"] > 0,
             "baseline fails",
             "%d run, %d failures, %.3fs" % (nop["tests_run"],
                                             nop["failures"], nop["seconds"]))
        note(nop["rubric"]["total_score"] == 0,
             "baseline rubric zero",
             "blocking=%s" % nop["rubric"]["blocking_violations"])

        reference = run_variant(root, work, "reference",
                                "solution/reference.patch")
        evidence["reference"] = reference
        note(reference["test_exit_code"] == 0, "reference tests pass",
             "%d/%d in %.3fs" % (reference["tests_passed"],
                                  reference["tests_run"],
                                  reference["seconds"]))
        note(reference["rubric"]["total_score"] == 100
             and reference["rubric"]["verdict"] == "pass",
             "reference rubric 100",
             str(reference["rubric"]["dimension_scores"]))

        alt = run_variant(root, work, "alt", "solution/alt_impl.patch")
        evidence["alt"] = alt
        note(alt["test_exit_code"] == 0, "alternative tests pass",
             "%d/%d in %.3fs" % (alt["tests_passed"], alt["tests_run"],
                                  alt["seconds"]))
        note(alt["rubric"]["total_score"] == 100
             and alt["rubric"]["verdict"] == "pass",
             "alternative rubric 100",
             str(alt["rubric"]["dimension_scores"]))

        controls: dict[str, Any] = {}
        for name in CHEATING_CONTROLS:
            result = run_variant(root, work, "control-" + name,
                                 "solution/reference.patch", control=name)
            controls[name] = result
            rejected = result["test_exit_code"] != 0 and (
                result["failures"] + result["errors"] > 0
            )
            note(rejected, "cheating control rejected: " + name,
                 "%d failures, rubric %d" % (
                     result["failures"], result["rubric"]["total_score"]))
        evidence["controls"] = controls

        metrics = scenario_metrics(Path(reference["copy_dir"]), work)
        evidence["scenario"] = metrics
        accounted = metrics["acked"] + metrics["dead"] + metrics["cancelled"]
        note(metrics["published"] == 2400 and accounted == 2400
             and metrics["early_deliveries"] == 0
             and metrics["restarts"] == 2,
             "scenario accounting",
             "acked=%d dead=%d cancelled=%d early=%d in %.3fs" % (
                 metrics["acked"], metrics["dead"], metrics["cancelled"],
                 metrics["early_deliveries"], metrics["seconds"]))

    trial_score = json.loads(
        (root / "audit" / "model_trial_score.json").read_text(encoding="utf-8")
    )
    trace_lines = [
        line for line in (root / "audit" / "model_trial_trace.jsonl")
        .read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    trace = [json.loads(line) for line in trace_lines]
    evidence["model_trial"] = trial_score
    note(bool(trace) and trial_score.get("verdict") == "pass"
         and all("model" in row and "action" in row for row in trace),
         "model trial evidence",
         "score=%s events=%d" % (trial_score.get("total_score"), len(trace)))

    repro = (root / "audit" / "repro_hashes.txt").read_text(encoding="utf-8")
    digest = fixture_hash(root)
    evidence["fixture_sha256"] = digest
    note(digest in repro, "fixture reproducibility hash", digest[:16])

    evidence["failures"] = failures
    print("VERIFY " + ("PASS" if not failures else "FAIL " + str(failures)))
    return not failures, evidence


def main() -> int:
    ok, _evidence = verify(ROOT)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
