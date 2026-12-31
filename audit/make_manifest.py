"""Regenerate audit/SHA256SUMS over every shipped file.

Run after the last file change. The manifest covers all files in
the package except itself, git internals, and bytecode caches.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    lines: list[str] = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT).as_posix()
        if relative == "audit/SHA256SUMS":
            continue
        if ".git" in path.parts or "__pycache__" in path.parts:
            continue
        if relative == ".gitignore" or ".ruff_cache" in path.parts:
            continue
        if path.suffix == ".pyc":
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append("%s  %s" % (digest, relative))
    manifest = ROOT / "audit" / "SHA256SUMS"
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("manifest entries: %d" % len(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
