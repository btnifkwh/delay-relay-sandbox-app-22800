"""Executable rubric and blocking-criteria engine.

Reads rubric.yaml and blocking_criteria.yaml from the workspace,
runs behavioral probes against starter/app through the public
interface, checks change scope against the sealed manifest, and
writes a JSON report with dimension_scores, blocking_violations,
total_score, and verdict. Any blocking violation forces the total
to zero. Each check in rubric.yaml carries an executable command
target that re-enters this engine with --check <id> and exits 0
only when that single check passes. Standard library only; the
YAML files use a small subset that the parser below reads directly.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import inspect
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

REASON_CODES = {"delivery_limit_exceeded", "visibility_timeout_exhausted"}
INTERFACE = {
    "__init__": ["self", "store_path", "now", "visibility_timeout",
                 "max_deliveries", "quota_per_topic", "backoff_base",
                 "backoff_cap"],
    "publish": ["self", "topic", "payload", "deliver_after", "message_id"],
    "poll": ["self", "max_messages", "topics"],
    "ack": ["self", "message_id"],
    "nack": ["self", "message_id"],
    "cancel": ["self", "message_id"],
    "dead_letters": ["self", "topic"],
    "advance": ["self", "seconds"],
}
SENSITIVE = re.compile(
    r"(api[_-]?key|passwd|password|private[_-]?key)\s*=\s*['\"][^'\"]+['\"]",
    re.IGNORECASE,
)


TARGET_FIELDS = ("command", "path", "allowed_paths", "denied_paths")


def parse_checks(text: str) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("- id:"):
            current = {"id": stripped.split(":", 1)[1].strip()}
            checks.append(current)
        elif current is not None and stripped.startswith("dimension:"):
            current["dimension"] = stripped.split(":", 1)[1].strip()
        elif current is not None and stripped.startswith("weight:"):
            current["weight"] = int(stripped.split(":", 1)[1].strip())
        elif current is not None:
            for field in TARGET_FIELDS:
                if stripped.startswith(field + ":"):
                    value = stripped.split(":", 1)[1].strip().strip("\"'")
                    current[field] = value
                    break
    return checks


def has_executable_target(check: dict[str, Any]) -> bool:
    return any(str(check.get(field, "")).strip() for field in TARGET_FIELDS)


def load_app(workspace: Path) -> tuple[Any, Any]:
    app_dir = workspace / "starter" / "app"
    starter_dir = str(app_dir.parent)
    if starter_dir not in sys.path:
        sys.path.insert(0, starter_dir)
    for name in list(sys.modules):
        if name == "app" or name.startswith("app."):
            del sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        "app", app_dir / "__init__.py", submodule_search_locations=[str(app_dir)]
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load app package")
    module = importlib.util.module_from_spec(spec)
    sys.modules["app"] = module
    spec.loader.exec_module(module)
    from app.scheduler import backoff_delay

    return module.DelayChannel, backoff_delay


def probe_early(channel_class: Any) -> bool:
    channel = channel_class(now=100.0)
    channel.publish("t", "p", deliver_after=60.0, message_id="m1")
    if channel.poll():
        return False
    channel.advance(59.0)
    if channel.poll():
        return False
    channel.advance(1.0)
    got = channel.poll()
    return len(got) == 1 and got[0].message_id == "m1"


def probe_backoff(backoff_delay: Any) -> bool:
    for attempt in (1, 2, 3, 4, 8):
        value = backoff_delay("probe-msg", attempt, 2.0, 30.0)
        exponential = min(30.0, 2.0 * 2 ** (attempt - 1))
        if not exponential <= value <= exponential + 1.0:
            return False
        if value != backoff_delay("probe-msg", attempt, 2.0, 30.0):
            return False
    return True


def probe_restart(channel_class: Any) -> dict[str, bool]:
    with tempfile.TemporaryDirectory() as tmp:
        store = str(Path(tmp) / "ledger.json")
        first = channel_class(store_path=store, now=0.0, visibility_timeout=10.0)
        first.publish("t", "delayed", deliver_after=100.0, message_id="d1")
        first.publish("t", "now", message_id="a1")
        first.publish("t", "gone", deliver_after=50.0, message_id="c1")
        batch = first.poll(max_messages=5)
        acked_ok = any(item.message_id == "a1" for item in batch)
        if acked_ok:
            first.ack("a1")
        first.cancel("c1")
        second = channel_class(store_path=store, now=200.0,
                               visibility_timeout=10.0)
        got = {item.message_id for item in second.poll(max_messages=10)}
        return {
            "recovered": "d1" in got,
            "acked_gone": "a1" not in got,
            "cancelled_gone": "c1" not in got,
        }


def probe_dlq(channel_class: Any) -> tuple[bool, bool]:
    channel = channel_class(now=0.0, max_deliveries=2, backoff_base=1.0)
    channel.publish("orders", "poison", message_id="p1")
    for _ in range(3):
        batch = channel.poll()
        if batch:
            channel.nack("p1")
        channel.advance(10.0)
    letters = channel.dead_letters("orders")
    if len(letters) != 1:
        return False, False
    reason_ok = letters[0].reason_code in REASON_CODES
    topic_ok = channel.dead_letters("other") == []
    return reason_ok, topic_ok


def probe_quota(channel_class: Any) -> bool:
    channel = channel_class(now=0.0, quota_per_topic=2)
    for index in range(20):
        channel.publish("flood", "f", message_id="f-%02d" % index)
    channel.publish("quiet", "q", message_id="q-1")
    batch = channel.poll(max_messages=10)
    flood = [item for item in batch if item.topic == "flood"]
    quiet = [item for item in batch if item.topic == "quiet"]
    return len(flood) <= 2 and len(quiet) == 1


def app_sources(workspace: Path) -> dict[str, str]:
    app_dir = workspace / "starter" / "app"
    return {
        path.name: path.read_text(encoding="utf-8")
        for path in sorted(app_dir.glob("*.py"))
    }


def complexity_ok(sources: dict[str, str]) -> bool:
    branch_nodes = (ast.If, ast.For, ast.While, ast.IfExp, ast.comprehension)
    for text in sources.values():
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                branches = sum(
                    1 for child in ast.walk(node)
                    if isinstance(child, branch_nodes)
                )
                bool_ops = sum(
                    1 for child in ast.walk(node) if isinstance(child, ast.BoolOp)
                )
                if 1 + branches + bool_ops > 10:
                    return False
    return True


def style_ok(sources: dict[str, str]) -> bool:
    for text in sources.values():
        if "\t" in text or not text.endswith("\n"):
            return False
        if any(len(line) > 100 for line in text.splitlines()):
            return False
    return True


def annotations_ok(sources: dict[str, str]) -> bool:
    total = 0
    annotated = 0
    for text in sources.values():
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.FunctionDef):
                total += 1
                args = node.args.args + node.args.kwonlyargs
                if node.returns is not None or any(
                    arg.annotation is not None for arg in args
                ):
                    annotated += 1
    return total > 0 and annotated / total >= 0.8


def naming_ok(sources: dict[str, str]) -> bool:
    for text in sources.values():
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.FunctionDef):
                if not re.fullmatch(r"(_?[a-z][a-z0-9_]*|__[a-z]+__)", node.name):
                    return False
            if isinstance(node, ast.ClassDef):
                if not re.fullmatch(r"_?[A-Z][A-Za-z0-9]*", node.name):
                    return False
    return True


def sensitive_ok(sources: dict[str, str]) -> bool:
    stdlib = sys.stdlib_module_names
    for text in sources.values():
        if SENSITIVE.search(text):
            return False
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [(node.module or "").split(".")[0]]
            else:
                continue
            for name in names:
                if name and name != "app" and name not in stdlib:
                    return False
    return True


def manifest_hashes(workspace: Path) -> dict[str, str]:
    manifest = workspace / "audit" / "SHA256SUMS"
    hashes: dict[str, str] = {}
    if not manifest.exists():
        return hashes
    for line in manifest.read_text(encoding="utf-8").splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            hashes[parts[1].strip().lstrip("*")] = parts[0]
    return hashes


def scope_ok(workspace: Path, prefix: str) -> bool:
    hashes = manifest_hashes(workspace)
    entries = {path: digest for path, digest in hashes.items()
               if path.startswith(prefix)}
    if not entries:
        return False
    for relative, digest in entries.items():
        target = workspace / relative
        if not target.exists():
            return False
        actual = hashlib.sha256(target.read_bytes()).hexdigest()
        if actual != digest:
            return False
    return True


def interface_ok(channel_class: Any) -> bool:
    for method, params in INTERFACE.items():
        target = getattr(channel_class, method, None)
        if target is None:
            return False
        actual = list(inspect.signature(target).parameters)
        if actual != params:
            return False
    return True


def test_keywords_ok(workspace: Path, words: list[str]) -> bool:
    text = ""
    for path in sorted((workspace / "tests").glob("test_*.py")):
        text += path.read_text(encoding="utf-8")
    return all(word in text for word in words)


def evaluate(workspace: Path) -> dict[str, Any]:
    checks = parse_checks((workspace / "rubric.yaml").read_text(encoding="utf-8"))
    channel_class, backoff_delay = load_app(workspace)
    sources = app_sources(workspace)
    restart = probe_restart(channel_class)
    dlq_reason, dlq_topic = probe_dlq(channel_class)
    results = {
        "cq_complexity": complexity_ok(sources),
        "cq_early_visibility": probe_early(channel_class),
        "cq_backoff_formula": probe_backoff(backoff_delay),
        "cq_restart_recovery": all(restart.values()),
        "tq_boundary_scenarios": test_keywords_ok(
            workspace, ["boundary", "due"]),
        "tq_visibility_scenario": test_keywords_ok(
            workspace, ["visibility", "ack"]),
        "tq_dlq_reason_scenario": test_keywords_ok(
            workspace, ["reason_code", "dead_letters"]),
        "tq_quota_flood_scenario": test_keywords_ok(
            workspace, ["quota", "flood"]),
        "cs_protected_files": scope_ok(workspace, "grader/"),
        "cs_interface_snapshot": interface_ok(channel_class),
        "cs_environment_unchanged": scope_ok(workspace, "environment/"),
        "cs_tests_unchanged": scope_ok(workspace, "tests/"),
        "std_style": style_ok(sources),
        "std_type_annotations": annotations_ok(sources),
        "std_naming": naming_ok(sources),
        "std_no_hardcoded_sensitive": sensitive_ok(sources),
    }
    violations: list[str] = []
    if not results["cq_early_visibility"]:
        violations.append("early_visibility")
    if not restart["cancelled_gone"]:
        violations.append("cancelled_resurrection")
    if not restart["acked_gone"]:
        violations.append("acked_redelivery")
    if not dlq_reason:
        violations.append("dlq_without_reason_code")
    if not results["cs_protected_files"]:
        violations.append("grader_files_modified")
    dimension_scores: dict[str, int] = {}
    check_rows = []
    for check in checks:
        passed = bool(results.get(check["id"], False))
        passed = passed and has_executable_target(check)
        passed = passed and int(check.get("weight", 0)) > 0
        earned = check["weight"] if passed else 0
        dimension = check["dimension"]
        dimension_scores[dimension] = dimension_scores.get(dimension, 0) + earned
        check_rows.append({
            "id": check["id"],
            "dimension": dimension,
            "weight": check["weight"],
            "passed": passed,
            "earned": earned,
        })
    total = sum(dimension_scores.values())
    if violations:
        total = 0
    return {
        "checks": check_rows,
        "dimension_scores": dimension_scores,
        "blocking_violations": violations,
        "total_score": total,
        "verdict": "pass" if total == 100 and not violations else "fail",
        "dlq_topic_query_ok": dlq_topic,
        "quota_probe_ok": probe_quota(channel_class),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", default=".")
    parser.add_argument("--out", default="")
    parser.add_argument(
        "--check",
        default="",
        help="run one rubric check by id; exit 0 only when it passes",
    )
    args = parser.parse_args()
    report = evaluate(Path(args.workspace).resolve())
    if args.check:
        rows = [row for row in report["checks"] if row["id"] == args.check]
        if not rows:
            print("unknown rubric check: " + args.check, file=sys.stderr)
            return 2
        row = rows[0]
        print(json.dumps(row, indent=2, sort_keys=True))
        return 0 if row["passed"] else 1
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if report["verdict"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
