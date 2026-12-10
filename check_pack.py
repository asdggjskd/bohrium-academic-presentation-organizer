#!/usr/bin/env python3
"""Deterministic package preflight; does not certify scientific quality."""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import yaml

ALLOWED = {".md", ".json", ".csv", ".txt", ".py", ".sh"}


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    failures = []
    notes = []
    files = []
    if not root.is_dir():
        print(f"FAIL: not a directory: {root}")
        return 1
    for path in root.rglob("*"):
        if path.is_symlink():
            failures.append(f"symlink: {path.relative_to(root)}")
        elif path.is_file():
            files.append(path)
    skill = root / "SKILL.md"
    if not skill.is_file():
        failures.append("missing root SKILL.md")
    else:
        text = skill.read_text(encoding="utf-8")
        lines = text.splitlines()
        if len(lines) > 60:
            failures.append(f"SKILL.md has {len(lines)} lines (>60)")
        try:
            if not lines or lines[0] != "---":
                raise ValueError("frontmatter must start at line 1")
            metadata = yaml.safe_load("\n".join(lines[1:lines.index("---", 1)]))
            if not isinstance(metadata, dict) or not metadata.get("name") or not metadata.get("description"):
                raise ValueError("name and description are required")
        except Exception as exc:
            failures.append(f"SKILL.md YAML: {exc}")
    if len(files) > 50:
        failures.append(f"file count {len(files)} >50")
    total = 0
    for path in files:
        relative = path.relative_to(root)
        size = path.stat().st_size
        total += size
        if size > 500_000:
            failures.append(f"file >500KB: {relative}")
        if path.suffix.lower() not in ALLOWED:
            failures.append(f"forbidden extension: {relative}")
            continue
        raw = path.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            failures.append(f"UTF-8 BOM: {relative}")
        if b"\r" in raw and path.suffix.lower() in {".py", ".sh", ".md", ".json"}:
            failures.append(f"CR/CRLF: {relative}")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            failures.append(f"not UTF-8: {relative}: {exc}")
            continue
        try:
            if path.suffix.lower() == ".py":
                ast.parse(text, filename=str(relative))
            elif path.suffix.lower() == ".json":
                json.loads(text)
        except Exception as exc:
            failures.append(f"parse: {relative}: {exc}")
    if total > 2_000_000:
        failures.append(f"total bytes {total} >2000000")
    github = root / "GITHUB_URL.txt"
    if not github.is_file():
        failures.append("missing GITHUB_URL.txt")
    else:
        first = github.read_text(encoding="utf-8").splitlines()[0].strip()
        if not first.startswith("https://github.com/") or "YOUR" in first or "example" in first.lower():
            failures.append("GITHUB_URL.txt first line is not a concrete public GitHub URL")
    example = root / "examples" / "case.json"
    if example.is_file():
        try:
            if json.loads(example.read_text(encoding="utf-8")).get("example_only") is not True:
                failures.append("example case must set example_only=true")
        except Exception:
            pass
    notes.append(f"files={len(files)} bytes={total} max_file={max((p.stat().st_size for p in files), default=0)}")
    for failure in failures:
        print(f"FAIL: {failure}")
    for note in notes:
        print(f"INFO: {note}")
    print("PREFLIGHT: PASS" if not failures else f"PREFLIGHT: FAIL ({len(failures)} errors)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
