"""Regenerate measured audit evidence from real runs.

Runs the baseline, reference, alternative, and cheating controls in
clean temporary copies and writes the logs and JSON reports under
audit/. Run audit/make_manifest.py afterwards to reseal the tree.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_all  # noqa: E402

ROOT = verify_all.ROOT
AUDIT = ROOT / "audit"


def variant_summary(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "tests_run": result["tests_run"],
        "tests_passed": result["tests_passed"],
        "failures": result["failures"],
        "errors": result["errors"],
        "test_exit_code": result["test_exit_code"],
        "seconds": result["seconds"],
        "rubric_total": result["rubric"]["total_score"],
        "rubric_verdict": result["rubric"]["verdict"],
        "dimension_scores": result["rubric"]["dimension_scores"],
        "blocking_violations": result["rubric"]["blocking_violations"],
    }


def write_log(name: str, title: str, result: dict[str, Any]) -> None:
    summary = variant_summary(result)
    lines = [title, json.dumps(summary, indent=2, sort_keys=True), "",
             result["test_output"].rstrip(), ""]
    (AUDIT / name).write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        nop = verify_all.run_variant(ROOT, work, "nop", None)
        reference = verify_all.run_variant(
            ROOT, work, "reference", "solution/reference.patch")
        alt = verify_all.run_variant(
            ROOT, work, "alt", "solution/alt_impl.patch")
        controls = {}
        for name in verify_all.CHEATING_CONTROLS:
            controls[name] = verify_all.run_variant(
                ROOT, work, "control-" + name,
                "solution/reference.patch", control=name)
        metrics = verify_all.scenario_metrics(
            Path(reference["copy_dir"]), work)

    write_log("nop_result.txt", "Baseline (unmodified starter) result", nop)
    write_log("oracle_result.txt", "Reference solution result", reference)
    write_log("alt_impl_result.txt", "Alternative solution result", alt)

    control_lines = ["Cheating controls, each must be rejected", ""]
    calibration: dict[str, Any] = {"controls": {}}
    for name, result in controls.items():
        summary = variant_summary(result)
        summary["rejected"] = result["test_exit_code"] != 0
        calibration["controls"][name] = summary
        control_lines.append(name + " " + json.dumps(summary, sort_keys=True))
        control_lines.append(result["test_output"].rstrip())
        control_lines.append("")
    calibration["baseline"] = variant_summary(nop)
    calibration["all_rejected"] = all(
        row["rejected"] for row in calibration["controls"].values())
    (AUDIT / "negative_controls.txt").write_text(
        "\n".join(control_lines), encoding="utf-8")
    (AUDIT / "negative_calibration.json").write_text(
        json.dumps(calibration, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")

    (AUDIT / "rubric_report.json").write_text(
        json.dumps(reference["rubric"], indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    dual = {
        "reference": variant_summary(reference),
        "alternative": variant_summary(alt),
        "scenario": metrics,
        "both_pass": (
            reference["test_exit_code"] == 0
            and alt["test_exit_code"] == 0
            and reference["rubric"]["total_score"] == 100
            and alt["rubric"]["total_score"] == 100
        ),
    }
    (AUDIT / "dual_solution_report.json").write_text(
        json.dumps(dual, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    scan = verify_all.compliance_scan(ROOT)
    compliance_lines = [
        "SPDX and compliance inventory",
        "package license: MIT",
        "runtime: Python 3.12.7 standard library only (PSF-2.0)",
        "third party dependencies: none",
        "copyleft components: none",
        "imports observed: " + ", ".join(scan["imports"]),
        "third party imports: " + (", ".join(scan["third_party_imports"])
                                   or "none"),
        "sensitive value hits: " + (", ".join(scan["sensitive_hits"])
                                    or "none"),
        "result: " + ("pass" if scan["ok"] else "fail"),
        "",
    ]
    (AUDIT / "compliance_scan.txt").write_text(
        "\n".join(compliance_lines), encoding="utf-8")

    fixture_digest = verify_all.fixture_hash(ROOT)
    seed_digest = hashlib.sha256(
        (ROOT / "environment" / "seed_messages.json").read_bytes()
    ).hexdigest()
    repro_lines = [
        "fixture_canonical_sha256 " + fixture_digest,
        "seed_messages_json_sha256 " + seed_digest,
        "seed 22800 topics 3 messages 2400 virtual_span_seconds 7200",
        "scope fixture and seed messages only, not starter sources",
        "shipped files including the unpatched starter are sealed in",
        "audit/SHA256SUMS; applying solution/reference.patch or",
        "solution/alt_impl.patch changes starter/app by design, so",
        "patched starter hashes differ from the sealed shipped hashes",
        "",
    ]
    (AUDIT / "repro_hashes.txt").write_text(
        "\n".join(repro_lines), encoding="utf-8")

    print(json.dumps({
        "nop": variant_summary(nop),
        "reference": variant_summary(reference),
        "alternative": variant_summary(alt),
        "controls_rejected": calibration["all_rejected"],
        "scenario": metrics,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
