"""Command line entry point."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from readme_rot.checks import Checker, Problem

SKIP = {"node_modules", "vendor", "dist", "build", "venv", "__pycache__"}


def find_markdown(root: Path) -> list[Path]:
    found = []
    for folder, folders, files in os.walk(root):
        folders[:] = sorted(f for f in folders if f not in SKIP and not f.startswith("."))
        found += [Path(folder, f) for f in sorted(files) if f.lower().endswith((".md", ".markdown"))]
    return found


def as_text(problems: list[Problem], checked: int) -> str:
    files = f"{checked} file" + ("" if checked == 1 else "s")
    if not problems:
        return f"No rot found in {files}."
    lines = []
    for p in problems:
        lines.append(f"{p.file}:{p.line}  {p.message}" + (f"  {p.hint}" if p.hint else ""))
    count = f"{len(problems)} problem" + ("" if len(problems) == 1 else "s")
    return "\n".join([*lines, "", f"Found {count} in {files}."])


def _escape(text: str, is_property: bool = False) -> str:
    text = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return text.replace(":", "%3A").replace(",", "%2C") if is_property else text


def as_github(problems: list[Problem]) -> str:
    """Workflow commands, which GitHub shows as notes on the changed lines."""
    return "\n".join(
        f"::error file={_escape(p.file, True)},line={p.line},title={p.rule}::{_escape(f'{p.message} {p.hint}'.strip())}"
        for p in problems
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="readme-rot", description="Find the parts of your README that stopped being true.")
    parser.add_argument("root", nargs="?", default=".", type=Path, help="project folder (default: this one)")
    parser.add_argument("--format", choices=["text", "json", "github"], default="text")
    args = parser.parse_args(argv)
    if not args.root.is_dir():
        parser.error(f"{args.root} is not a folder")

    root = args.root.resolve()
    checker = Checker(root)
    files = find_markdown(root)
    problems = [problem for path in files for problem in checker.check(path)]

    if args.format == "json":
        print(json.dumps([p.as_dict() for p in problems], indent=2))
    elif args.format == "github":
        if problems:
            print(as_github(problems))
    else:
        print(as_text(problems, len(files)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
