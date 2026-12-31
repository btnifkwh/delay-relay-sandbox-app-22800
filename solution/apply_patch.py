#!/usr/bin/env python3
"""Apply a unified diff without requiring git or patch binaries.

Usage:
  python3 solution/apply_patch.py <patch> [root]
  python3 solution/apply_patch.py --reverse <patch> [root]
  python3 solution/apply_patch.py --check <patch> [root]

Forward application is idempotent.  When the target already
contains the requested patch, the applier confirms that state
by reversing and reapplying it in memory.  For the shipped
reference and alternative pair it can also convert a target
holding the sibling patch by reversing that patch first, which
matters in live verification where the workspace may already be
patched so the API service runs the oracle or alternative code
while the verifier stages fresh copies from it.  A strict
reverse only succeeds when the named patch is actually present,
which lets callers reconstruct the baseline.  All changes are
simulated in memory before any file is written.
"""
import os
import re
import stat
import sys

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
SIBLINGS = {
    "reference.patch": "alt_impl.patch",
    "alt_impl.patch": "reference.patch",
}


class PatchError(ValueError):
    pass


def clean_path(raw):
    path = raw.strip().split("\t")[0].strip()
    if path == "/dev/null":
        return None
    if path.startswith(("a/", "b/")):
        path = path[2:]
    parts = path.split("/")
    if not path or os.path.isabs(path) or ".." in parts:
        raise PatchError("unsafe patch path: %r" % raw)
    return path


def parse_patch(text):
    files = []
    current = None
    hunk = None
    pending_old = None
    old_left = 0
    new_left = 0
    for line in text.splitlines():
        if hunk is not None and (old_left > 0 or new_left > 0):
            if line.startswith("\\"):
                hunk["lines"].append(line)
                continue
            if line == "":
                entry = " "
            elif line[:1] in (" ", "+", "-"):
                entry = line
            else:
                entry = " " + line
            tag = entry[:1]
            if tag == " ":
                old_left -= 1
                new_left -= 1
            elif tag == "-":
                old_left -= 1
            else:
                new_left -= 1
            if old_left < 0 or new_left < 0:
                raise PatchError("hunk line counts do not reconcile")
            hunk["lines"].append(entry)
            continue
        hunk = None
        if line.startswith("diff --git "):
            current = None
            pending_old = None
            continue
        if line.startswith("--- "):
            pending_old = clean_path(line[4:])
            current = None
            continue
        if line.startswith("+++ "):
            new_path = clean_path(line[4:])
            old_path = pending_old
            if old_path is None and new_path is not None:
                old_path = new_path
            current = {"old_path": old_path, "new_path": new_path,
                       "path": new_path or old_path, "hunks": []}
            files.append(current)
            pending_old = None
            continue
        if line.startswith("@@ ") and current is not None:
            match = HUNK_RE.match(line)
            if not match:
                raise PatchError("bad hunk header: %s" % line)
            hunk = {"old_start": int(match.group(1)),
                    "old_count": int(match.group(2) or "1"),
                    "new_start": int(match.group(3)),
                    "new_count": int(match.group(4) or "1"),
                    "lines": []}
            current["hunks"].append(hunk)
            old_left = hunk["old_count"]
            new_left = hunk["new_count"]
            continue
    if hunk is not None and (old_left > 0 or new_left > 0):
        raise PatchError("truncated patch hunk")
    if not files:
        raise PatchError("no file sections in patch")
    for entry in files:
        if not entry["hunks"]:
            raise PatchError("no hunks for %s" % entry["path"])
    return files


def reverse_files(files):
    reversed_files = []
    for entry in files:
        hunks = []
        for hunk in entry["hunks"]:
            lines = []
            for line in hunk["lines"]:
                tag = line[:1]
                if tag == "+":
                    lines.append("-" + line[1:])
                elif tag == "-":
                    lines.append("+" + line[1:])
                else:
                    lines.append(line)
            hunks.append({"old_start": hunk["new_start"],
                          "old_count": hunk["new_count"],
                          "new_start": hunk["old_start"],
                          "new_count": hunk["old_count"],
                          "lines": lines})
        reversed_files.append({
            "old_path": entry["new_path"],
            "new_path": entry["old_path"],
            "path": entry["old_path"] or entry["new_path"],
            "hunks": hunks})
    return reversed_files


def find_block(source, block, cursor, expected):
    if not block:
        return min(max(expected, cursor), len(source))
    matches = []
    for index in range(cursor, len(source) - len(block) + 1):
        if source[index:index + len(block)] == block:
            matches.append(index)
    if not matches:
        return None
    return min(matches, key=lambda i: (abs(i - expected), i))


def hunk_variants(lines):
    body = [line for line in lines if not line.startswith("\\")]
    leading = 0
    while leading < len(body) and body[leading].startswith(" "):
        leading += 1
    trailing = 0
    while (trailing < len(body) - leading
           and body[len(body) - 1 - trailing].startswith(" ")):
        trailing += 1
    variants = []
    for start_trim in range(min(3, leading) + 1):
        for end_trim in range(min(3, trailing) + 1):
            end = len(body) - end_trim if end_trim else len(body)
            variants.append((start_trim + end_trim,
                             body[start_trim:end]))
    variants.sort(key=lambda item: item[0])
    return variants


def apply_hunks(original, hunks, path):
    source = original.splitlines()
    output = []
    cursor = 0
    offset = 0
    for hunk in hunks:
        expected = (hunk["old_start"] - 1
                    if hunk["old_start"] > 0 else 0) + offset
        candidates = []
        for fuzz, lines in hunk_variants(hunk["lines"]):
            old_block = [line[1:] for line in lines
                         if line[:1] in (" ", "-")]
            new_block = [line[1:] for line in lines
                         if line[:1] in (" ", "+")]
            position = find_block(source, old_block, cursor, expected)
            if position is not None:
                candidates.append((fuzz, abs(position - expected),
                                   position, old_block, new_block))
        if not candidates:
            raise PatchError(
                "context mismatch in %s near line %d"
                % (path, max(expected + 1, 1)))
        candidates.sort(key=lambda item: (item[0], item[1], item[2]))
        _fuzz, _dist, position, old_block, new_block = candidates[0]
        output.extend(source[cursor:position])
        output.extend(new_block)
        cursor = position + len(old_block)
        offset = len(output) - cursor
    output.extend(source[cursor:])
    return "\n".join(output) + ("\n" if output else "")


def apply_files(state, files):
    result = dict(state)
    for entry in files:
        source_path = entry["old_path"] or entry["new_path"]
        target_path = entry["new_path"] or entry["old_path"]
        original = result.get(source_path)
        if entry["old_path"] is None:
            if original not in (None, ""):
                raise PatchError("%s already exists" % source_path)
            original = ""
        elif original is None:
            raise PatchError("missing file %s" % source_path)
        updated = apply_hunks(original, entry["hunks"], source_path)
        if entry["new_path"] is None:
            result.pop(source_path, None)
        else:
            if target_path != source_path:
                result.pop(source_path, None)
            result[target_path] = updated
    return result


def load_state(root, files):
    state = {}
    paths = set()
    for entry in files:
        for key in ("old_path", "new_path"):
            if entry[key]:
                paths.add(entry[key])
    for path in paths:
        full = os.path.join(root, path)
        if os.path.exists(full):
            with open(full, encoding="utf-8") as handle:
                state[path] = handle.read()
    return state


def write_state(root, before, after):
    for path in sorted(set(before) | set(after)):
        full = os.path.join(root, path)
        if path not in after:
            if os.path.exists(full):
                os.remove(full)
            continue
        if before.get(path) == after[path]:
            continue
        directory = os.path.dirname(full)
        if directory:
            os.makedirs(directory, exist_ok=True)
        if os.path.exists(full):
            mode = stat.S_IMODE(os.stat(full).st_mode)
            os.chmod(full, mode | stat.S_IWUSR)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(after[path])


def load_patch(path):
    with open(path, encoding="utf-8") as handle:
        return parse_patch(handle.read())


def try_apply(root, files):
    state = load_state(root, files)
    return state, apply_files(state, files)


def already_applied(root, files):
    """True when reversing then reapplying reproduces the tree."""
    try:
        _state, reversed_state = try_apply(
            root, reverse_files(files))
    except PatchError:
        return False
    try:
        restored = apply_files(reversed_state, files)
    except PatchError:
        return False
    current = load_state(root, files)
    return all(restored.get(path) == current.get(path)
               for path in current)


def convert_from_sibling(patch_path, root, files):
    sibling_name = SIBLINGS.get(os.path.basename(patch_path))
    if not sibling_name:
        return False
    sibling_path = os.path.join(os.path.dirname(
        os.path.abspath(patch_path)), sibling_name)
    if not os.path.exists(sibling_path):
        return False
    sibling_files = load_patch(sibling_path)
    try:
        state, baseline = try_apply(
            root, reverse_files(sibling_files))
    except PatchError:
        return False
    # Sibling and target touch the same files; load a union state
    # so the forward application sees every baseline file.
    union_files = sibling_files + files
    full_state = load_state(root, union_files)
    merged = dict(full_state)
    merged.update(baseline)
    try:
        updated = apply_files(merged, files)
    except PatchError:
        return False
    write_state(root, full_state, updated)
    return True


def main(argv):
    args = list(argv)
    mode = "apply"
    if args and args[0] in ("--reverse", "--check"):
        mode = args.pop(0)[2:]
    if not args:
        sys.stderr.write(
            "usage: apply_patch.py [--reverse|--check] <patch> [root]\n")
        return 2
    patch_path = args[0]
    root = args[1] if len(args) > 1 else os.getcwd()
    files = load_patch(patch_path)
    if mode == "check":
        try:
            try_apply(root, files)
        except PatchError as exc:
            sys.stderr.write("check failed: %s\n" % exc)
            return 1
        print("patch applies cleanly")
        return 0
    if mode == "reverse":
        try:
            state, updated = try_apply(root, reverse_files(files))
        except PatchError as exc:
            sys.stderr.write("reverse failed: %s\n" % exc)
            return 1
        write_state(root, state, updated)
        print("patch reversed")
        return 0
    try:
        state, updated = try_apply(root, files)
    except PatchError:
        if already_applied(root, files):
            print("patch already applied")
            return 0
        if convert_from_sibling(patch_path, root, files):
            print("converted from sibling patch")
            return 0
        sys.stderr.write("apply failed: context mismatch\n")
        return 1
    write_state(root, state, updated)
    print("patch applied")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
