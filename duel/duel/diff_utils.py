from __future__ import annotations

import fnmatch
import io
import os
import re
import shutil
from dataclasses import dataclass
from typing import Dict, List, Tuple

ALLOWED_STATIC = {
    "pyproject.toml",
    "package/__init__.py",
    "package/cli.py",
    "README.md",
    "requirements.txt",
}
ALLOWED_GLOBS = ["tests/test_*.py"]

BEGIN_MARK = "*** Begin Patch"
END_MARK = "*** End Patch"
ADD_FILE_MARK = "*** Add File: "
UPDATE_FILE_MARK = "*** Update File: "
DELETE_FILE_MARK = "*** Delete File: "


@dataclass
class FilePatch:
    path: str
    action: str  # add|update|delete
    diff_lines: List[str]


class PatchError(RuntimeError):
    pass


def is_allowed_path(path: str) -> bool:
    norm = path.replace("\\", "/").lstrip("./")
    if norm in ALLOWED_STATIC:
        return True
    return any(fnmatch.fnmatch(norm, pat) for pat in ALLOWED_GLOBS)


def _split_patch_blocks(text: str) -> List[FilePatch]:
    if BEGIN_MARK not in text or END_MARK not in text:
        raise PatchError("Patch must be wrapped by *** Begin Patch / *** End Patch")
    body = text.split(BEGIN_MARK, 1)[1].split(END_MARK, 1)[0]
    lines = [ln.rstrip("\n") for ln in body.splitlines()]

    patches: List[FilePatch] = []
    idx = 0
    while idx < len(lines):
        line = lines[idx].strip()
        if not line:
            idx += 1
            continue
        if line.startswith(ADD_FILE_MARK):
            path = line[len(ADD_FILE_MARK) :].strip()
            action = "add"
            idx += 1
        elif line.startswith(UPDATE_FILE_MARK):
            path = line[len(UPDATE_FILE_MARK) :].strip()
            action = "update"
            idx += 1
        elif line.startswith(DELETE_FILE_MARK):
            path = line[len(DELETE_FILE_MARK) :].strip()
            action = "delete"
            idx += 1
        else:
            raise PatchError(f"Expected file marker, got: {line}")

        diff_lines: List[str] = []
        while idx < len(lines):
            nxt = lines[idx]
            if nxt.startswith(ADD_FILE_MARK) or nxt.startswith(UPDATE_FILE_MARK) or nxt.startswith(DELETE_FILE_MARK):
                break
            diff_lines.append(nxt)
            idx += 1
        patches.append(FilePatch(path=path, action=action, diff_lines=diff_lines))
    return patches


_HUNK_RE = re.compile(r"^@@ -(?P<o_start>\d+),(?P<o_count>\d+) \+(?P<n_start>\d+),(?P<n_count>\d+) @@")


def _apply_unified_hunks(original: str, hunks: List[str]) -> str:
    orig_lines = original.splitlines()
    out: List[str] = []
    o_idx = 0  # 0-based index into orig_lines

    i = 0
    while i < len(hunks):
        m = _HUNK_RE.match(hunks[i])
        if not m:
            # Skip non-hunk lines (e.g., --- / +++)
            i += 1
            continue
        i += 1
        o_start = int(m.group("o_start"))
        # Append unchanged lines before this hunk
        while o_idx < o_start - 1 and o_idx < len(orig_lines):
            out.append(orig_lines[o_idx])
            o_idx += 1

        # Process hunk body
        while i < len(hunks) and not hunks[i].startswith("@@"):
            line = hunks[i]
            if not line:
                out.append("")
                i += 1
                continue
            tag = line[0]
            content = line[1:] if len(line) > 0 else ""
            if tag == ' ':
                # context
                if o_idx >= len(orig_lines) or orig_lines[o_idx] != content:
                    raise PatchError("Context mismatch while applying patch")
                out.append(content)
                o_idx += 1
            elif tag == '-':
                # remove
                if o_idx >= len(orig_lines) or orig_lines[o_idx] != content:
                    raise PatchError("Deletion mismatch while applying patch")
                o_idx += 1
            elif tag == '+':
                # add
                out.append(content)
            else:
                # unknown line type; ignore
                pass
            i += 1

    # append remaining original
    while o_idx < len(orig_lines):
        out.append(orig_lines[o_idx])
        o_idx += 1

    return "\n".join(out) + ("\n" if original.endswith("\n") or any(l.endswith("\n") for l in [original]) else "")


def apply_patch_text(patch_text: str, target_dir: str) -> List[str]:
    """
    Apply a unified multi-file patch to target_dir. Enforces allowlist.
    Returns list of changed file paths (relative).
    """
    changed: List[str] = []
    file_patches = _split_patch_blocks(patch_text)
    for fp in file_patches:
        rel = fp.path.replace("\\", "/").lstrip("./")
        if not is_allowed_path(rel):
            raise PatchError(f"Path not allowed by policy: {rel}")
        abs_path = os.path.join(target_dir, rel)
        os.makedirs(os.path.dirname(abs_path) or target_dir, exist_ok=True)

        if fp.action == "delete":
            if os.path.exists(abs_path):
                os.remove(abs_path)
                changed.append(rel)
            continue

        original = ""
        if os.path.exists(abs_path):
            with io.open(abs_path, "r", encoding="utf-8") as f:
                original = f.read()
        # Filter out leading file headers '---' and '+++'; keep hunks
        hunks = [ln for ln in fp.diff_lines if ln.startswith("@@") or (ln and ln[0] in " +-" and not ln.startswith("---") and not ln.startswith("+++"))]
        if not hunks:
            # If no hunks, try treating the diff_lines as full-file content with leading '+'
            payload = [ln[1:] if ln.startswith("+") else ln for ln in fp.diff_lines]
            new_content = "\n".join(payload).rstrip("\n") + "\n"
        else:
            new_content = _apply_unified_hunks(original, hunks)
        with io.open(abs_path, "w", encoding="utf-8") as f:
            f.write(new_content)
        changed.append(rel)
    return changed


def snapshot_allowed_tree(root_dir: str) -> Dict[str, str]:
    """Return mapping of allowed relative paths to file content."""
    result: Dict[str, str] = {}
    for base, _, files in os.walk(root_dir):
        for fname in files:
            rel = os.path.relpath(os.path.join(base, fname), root_dir)
            rel_posix = rel.replace("\\", "/")
            if is_allowed_path(rel_posix):
                with open(os.path.join(root_dir, rel), "r", encoding="utf-8") as f:
                    result[rel_posix] = f.read()
    return result


def format_tree_listing(root_dir: str) -> str:
    """Return a simple tree listing (allowed files only)."""
    entries: List[str] = []
    for path in sorted(snapshot_allowed_tree(root_dir).keys()):
        entries.append(path)
    return "\n".join(entries) 