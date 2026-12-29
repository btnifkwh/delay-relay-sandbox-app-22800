"""Apply a unified diff with only the Python standard library.

The container image ships no patch or git binary, so solve.sh uses
this small applier. It verifies every context and removed line
before writing, and refuses to apply a hunk that does not match.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def parse_patch(text: str) -> list[tuple[str, list[tuple[int, list[str]]]]]:
    files: list[tuple[str, list[tuple[int, list[str]]]]] = []
    current: tuple[str, list[tuple[int, list[str]]]] | None = None
    hunk: tuple[int, list[str]] | None = None
    for line in text.splitlines():
        if line.startswith("--- a/"):
            hunk = None
        elif line.startswith("+++ b/"):
            current = (line[6:], [])
            files.append(current)
            hunk = None
        elif line.startswith("@@ ") and current is not None:
            match = HUNK.match(line)
            if match is None:
                raise ValueError("bad hunk header: " + line)
            hunk = (int(match.group(1)), [])
            current[1].append(hunk)
        elif hunk is not None and line[:1] in (" ", "+", "-"):
            hunk[1].append(line)
    return files


def apply_hunks(original: list[str], hunks: list[tuple[int, list[str]]],
                path: str) -> list[str]:
    lines = list(original)
    offset = 0
    for start, body in hunks:
        index = start - 1 + offset
        cursor = index
        replacement: list[str] = []
        for entry in body:
            tag, content = entry[0], entry[1:]
            if tag == " ":
                if cursor >= len(lines) or lines[cursor] != content:
                    raise ValueError("context mismatch in " + path)
                replacement.append(content)
                cursor += 1
            elif tag == "-":
                if cursor >= len(lines) or lines[cursor] != content:
                    raise ValueError("removal mismatch in " + path)
                cursor += 1
            else:
                replacement.append(content)
        lines[index:cursor] = replacement
        offset += len(replacement) - (cursor - index)
    return lines


def main() -> int:
    patch_path = Path(sys.argv[1])
    root = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(".")
    text = patch_path.read_text(encoding="utf-8")
    for relative, hunks in parse_patch(text):
        target = root / relative
        original = target.read_text(encoding="utf-8").splitlines()
        updated = apply_hunks(original, hunks, relative)
        target.write_text("\n".join(updated) + "\n", encoding="utf-8")
        print("patched " + relative)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
