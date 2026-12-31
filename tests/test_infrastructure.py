"""Static infrastructure checks for the packaged task.

These tests read the shipped tree only. They pin the container
contract: locked drivers, live Postgres and Redis services, no
answer material in the image or the solve mount, an acyclic
milestone DAG, executable rubric checks, and a starter package
with real depth and no orphan modules.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
import unittest
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


class ContainerContractTest(unittest.TestCase):
    def test_dockerfile_leaks_no_answer_material(self) -> None:
        text = read("Dockerfile")
        for banned in ("tests/", "solution/", "checkpoints/",
                       "audit/", "verifier/", "verification/"):
            self.assertNotIn(banned, text)
        self.assertIn("python:3.12.7-slim-bookworm", text)
        self.assertIn("requirements.lock", text)

    def test_compose_runs_live_stores_and_services(self) -> None:
        text = read("docker-compose.yml")
        for needle in ("postgres:16.4-alpine", "redis:7.2-alpine",
                       "relay_internal", "REQUIRE_LIVE_INFRA",
                       "audit/live_verify.py", "service_healthy"):
            self.assertIn(needle, text)
        self.assertNotIn("network_mode: none", text)
        self.assertIn("./starter/app:/workspace/starter/app:ro", text)
        self.assertIn(
            "./service/relay_service:/workspace/service/relay_service:ro",
            text)
        solve = text.split("  solve:")[1].split("  verify:")[0]
        for banned in ("solution", "tests", "audit", "grader"):
            self.assertNotIn("./" + banned, solve)

    def test_requirements_are_pinned(self) -> None:
        lines = [line for line in read("requirements.lock").splitlines()
                 if line.strip()]
        self.assertTrue(lines)
        for line in lines:
            self.assertIn("==", line)
        self.assertIn("pg8000==1.31.2", lines)
        self.assertIn("redis==5.2.1", lines)

    def test_spdx_inventory_has_no_copyleft(self) -> None:
        inventory = json.loads(read("spdx_inventory.json"))
        self.assertEqual(inventory["spdxVersion"], "SPDX-2.3")
        names = {pkg["name"] for pkg in inventory["packages"]}
        for expected in ("pg8000", "redis", "postgres", "python"):
            self.assertIn(expected, names)
        for pkg in inventory["packages"]:
            license_id = pkg["licenseConcluded"]
            self.assertNotIn("GPL", license_id)
            self.assertNotIn("AGPL", license_id)
            self.assertNotIn("LGPL", license_id)


class StarterDepthTest(unittest.TestCase):
    def test_starter_has_real_depth(self) -> None:
        sources = sorted((ROOT / "starter" / "app").glob("*.py"))
        modules = [path for path in sources
                   if path.name not in ("__init__.py", "__main__.py")]
        total = sum(path.stat().st_size for path in modules)
        self.assertGreaterEqual(len(modules), 10)
        self.assertGreaterEqual(total, 45000)

    def test_no_orphan_modules(self) -> None:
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
        for path in app_dir.glob("*.py"):
            if path.name in ("__init__.py", "__main__.py", "channel.py"):
                continue
            self.assertIn(path.stem, imported, path.name)

    def test_no_duplicate_code_files(self) -> None:
        seen: dict[str, str] = {}
        for path in ROOT.rglob("*.py"):
            if ".git" in path.parts:
                continue
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertNotIn(digest, seen, str(path))
            seen[digest] = str(path)

    def test_no_fake_trial_script_and_host_evidence_present(
            self) -> None:
        for path in ROOT.rglob("*"):
            if ".git" in path.parts:
                continue
            self.assertNotEqual("model_trial.py", path.name)
        for relative in (
                "audit/live_compose_proof.txt",
                "audit/model_trial_diff.patch",
                "audit/model_trial_log.jsonl",
                "audit/model_trial_report.md",
                "milestones/trace.jsonl"):
            target = ROOT / relative
            self.assertTrue(target.is_file(), relative)
            self.assertGreater(target.stat().st_size, 0, relative)


class GradingShapeTest(unittest.TestCase):
    def test_rubric_checks_are_executable_and_sum_to_100(self) -> None:
        text = read("rubric.yaml")
        weights = [int(value) for value in re.findall(r"weight: (\d+)", text)]
        commands = re.findall(r'command: "([^"]+)"', text)
        self.assertEqual(sum(weights), 100)
        self.assertEqual(len(weights), len(commands))
        self.assertGreaterEqual(len(weights), 10)

    def test_milestone_dag_is_acyclic(self) -> None:
        dag = json.loads(read("milestones/DAG.json"))
        graph = {row["id"]: row["depends_on"] for row in dag["milestones"]}
        for row in dag["milestones"]:
            checkpoint = ROOT / row["checkpoint"] / "verify.sh"
            self.assertTrue(checkpoint.exists(), str(checkpoint))
            script = checkpoint.read_text(encoding="utf-8")
            self.assertIn("PYTHONDONTWRITEBYTECODE=1", script)
            self.assertIn("python3 -B", script)
            self.assertNotIn("| tail", script)
        visiting: set[str] = set()
        done: set[str] = set()

        def visit(node: str) -> None:
            self.assertNotIn(node, visiting)
            if node in done:
                return
            visiting.add(node)
            for parent in graph[node]:
                visit(parent)
            visiting.discard(node)
            done.add(node)

        for node in graph:
            visit(node)

    def test_dual_patches_are_independent(self) -> None:
        reference = read("solution/reference.patch")
        alternative = read("solution/alt_impl.patch")
        self.assertTrue(reference.strip())
        self.assertTrue(alternative.strip())
        ratio = SequenceMatcher(None, reference, alternative).ratio()
        self.assertLess(ratio, 0.45)


if __name__ == "__main__":
    unittest.main()
