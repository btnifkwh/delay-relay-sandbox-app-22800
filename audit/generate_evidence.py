#!/usr/bin/env python3
"""Regenerate measured evidence files under audit/.

Runs the baseline, reference, alternative, and cheating
control stagings for real and writes their measured outcomes.
Run manually after the last code change, before resealing the
manifest. Verification entrypoints never call this script, so
sealed evidence is never rewritten during a verify run.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import verify_all as va  # noqa: E402

ROOT = va.ROOT
AUDIT = ROOT / "audit"


def write_log(name: str, title: str, proc) -> None:
    body = (proc.stdout or "") + (proc.stderr or "")
    text = "%s\nreturncode=%d\n%s" % (title, proc.returncode, body)
    (AUDIT / name).write_text(text, encoding="utf-8")


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        parent = Path(tmp)
        baseline = va.stage(parent, "baseline")
        nop = va.run_tests(baseline, va.BEHAVIOR)
        write_log("nop_result.txt",
                  "Baseline (unmodified starter) result", nop)

        reports = {}
        for label, patch, log_name in (
            ("oracle", "reference.patch", "oracle_result.txt"),
            ("alt", "alt_impl.patch", "alt_impl_result.txt"),
        ):
            tree = va.stage(parent, label, patch)
            proc = va.run_tests(tree, va.full_modules())
            write_log(log_name, "%s solution result" % label, proc)
            reports[label] = va.rubric_report(tree, parent)

        controls = va.control_results(parent)
        lines = ["Negative controls (each must be rejected)"]
        for name, rejected, detail in controls:
            lines.append("%s rejected=%s %s" % (name, rejected, detail))
        (AUDIT / "negative_controls.txt").write_text(
            "\n".join(lines) + "\n", encoding="utf-8")
        (AUDIT / "negative_calibration.json").write_text(
            json.dumps(
                [{"control": name, "rejected": rejected}
                 for name, rejected, _detail in controls],
                indent=2, sort_keys=True) + "\n",
            encoding="utf-8")

        reference = (ROOT / "solution" / "reference.patch").read_text(
            encoding="utf-8")
        alternative = (ROOT / "solution" / "alt_impl.patch").read_text(
            encoding="utf-8")
        dual = {
            "reference_patch_bytes": len(reference.encode("utf-8")),
            "alt_patch_bytes": len(alternative.encode("utf-8")),
            "similarity": round(
                SequenceMatcher(None, reference, alternative).ratio(), 4),
            "oracle_rubric_total": reports["oracle"]["total_score"],
            "alt_rubric_total": reports["alt"]["total_score"],
            "nop_failed": nop.returncode != 0,
            "controls_rejected": all(item[1] for item in controls),
        }
        (AUDIT / "dual_solution_report.json").write_text(
            json.dumps(dual, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        (AUDIT / "rubric_report.json").write_text(
            json.dumps(reports["oracle"], indent=2, sort_keys=True) + "\n",
            encoding="utf-8")

        proc = va.run(
            [sys.executable, "-B", "audit/compliance_scan.py"], ROOT)
        (AUDIT / "compliance_scan.txt").write_text(
            proc.stdout, encoding="utf-8")

        sys.path.insert(0, str(ROOT / "environment"))
        import channel_sim  # noqa: E402

        fixture = channel_sim.fixture_bytes()
        seed_file = (ROOT / "environment" / "seed_messages.json").read_bytes()
        repro = [
            "fixture_sha256=" + hashlib.sha256(fixture).hexdigest(),
            "seed_file_sha256=" + hashlib.sha256(seed_file).hexdigest(),
            "scope: fixture and seed messages only, not starter sources",
            "shipped files including the unpatched starter are sealed",
            "in audit/SHA256SUMS; solution patches change starter/app",
            "by design, so a patched starter hash differs from the",
            "sealed shipped hash and that is expected, not drift",
        ]
        (AUDIT / "repro_hashes.txt").write_text(
            "\n".join(repro) + "\n", encoding="utf-8")
    print("evidence regenerated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
