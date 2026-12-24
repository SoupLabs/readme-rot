"""Compare what a Markdown file says with what is really in the project."""

from __future__ import annotations

import json
import re
import shlex
from dataclasses import asdict, dataclass
from difflib import get_close_matches
from pathlib import Path
from urllib.parse import unquote

from readme_rot.markdown import Document, Item, parse

EXTERNAL = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//)", re.I)
SEPARATORS = {"&&", "||", ";", "|", "&"}
MAKE_TARGET = re.compile(r"^([A-Za-z0-9_./ -]+?)\s*:(?!=)")
RUNNERS = {"npm", "pnpm", "yarn", "bun"}
# After one of these we no longer know which folder commands run in.
UNKNOWN_FOLDER = {"cd", "pushd", "popd"}


@dataclass(frozen=True)
class Problem:
    file: str
    line: int
    rule: str
    message: str
    hint: str = ""

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def did_you_mean(name: str, options: list[str]) -> str:
    close = get_close_matches(name, options, n=1, cutoff=0.6)
    return f'Did you mean "{close[0]}"?' if close else ""


def exact_path(path: Path, root: Path) -> bool:
    """Path.exists, but case-sensitive everywhere.

    macOS and Windows open "Docs/Guide.md" when the file is "docs/guide.md".
    GitHub and Linux do not, so the link works for the author and nobody else.
    """
    current = root
    for part in path.relative_to(root).parts:
        if not current.is_dir() or part not in {child.name for child in current.iterdir()}:
            return False
        current /= part
    return True


class Checker:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self._documents: dict[Path, Document] = {}

    def document(self, path: Path) -> Document:
        if path not in self._documents:
            self._documents[path] = parse(path.read_text(encoding="utf-8", errors="replace"))
        return self._documents[path]

    def check(self, path: Path) -> list[Problem]:
        path = path.resolve()
        name = path.relative_to(self.root).as_posix()
        doc = self.document(path)
        found = [self._check_link(path, link) for link in doc.links]
        found += self._check_commands(doc.commands)
        problems = [Problem(name, *problem) for problem in found if problem]
        return sorted(set(problems), key=lambda p: (p.line, p.rule, p.message))

    # Links

    def _check_link(self, source: Path, link: Item):
        target = unquote(link.text)
        if EXTERNAL.match(target):
            return None
        location, _, anchor = target.partition("#")
        location = location.partition("?")[0]
        if location:
            base = self.root if location.startswith("/") else source.parent
            path = Path(_normalize(base / location.lstrip("/")))
            if not path.is_relative_to(self.root):
                return None  # e.g. ../../issues, which GitHub resolves on the website
            if not exact_path(path, self.root):
                return link.line, "missing-file", f"{location} does not exist", self._similar_file(path)
        else:
            path = source
        if anchor and path.suffix.lower() in {".md", ".markdown"}:
            anchors = self.document(path).anchors
            if anchor.lower() not in {a.lower() for a in anchors}:
                return link.line, "missing-heading", f"There is no heading for #{anchor}", did_you_mean(anchor, sorted(anchors))
        return None

    def _similar_file(self, path: Path) -> str:
        if not path.parent.is_dir():
            return ""
        names = {child.name.lower(): child.name for child in path.parent.iterdir()}
        close = get_close_matches(path.name.lower(), list(names), n=1, cutoff=0.6)
        return f'Did you mean "{names[close[0]]}"?' if close else ""

    # Commands

    def _check_commands(self, commands: list[Item]):
        for command in commands:
            for words in _split(command.text):
                if words[0] in UNKNOWN_FOLDER:
                    return  # Everything after this runs somewhere we can't be sure of.
                problem = self._check_words(words)
                if problem:
                    yield command.line, *problem

    def _check_words(self, words: list[str]):
        tool, args = words[0], words[1:]
        if tool in RUNNERS and len(args) >= 2 and args[0] == "run" and not args[1].startswith("-"):
            return self._check_script(args[1])
        if tool == "npm" and args and args[0] in {"test", "start"}:
            return self._check_script(args[0])
        if tool == "make" and args and re.fullmatch(r"[\w./-]+", args[0]) and not args[0].startswith("-"):
            return self._check_make(args[0])
        if tool in {"python", "python3", "node", "bash", "sh"} and args:
            if re.fullmatch(r"[\w./-]+\.(py|js|mjs|cjs|sh)", args[0]) and not args[0].startswith("/"):
                return self._check_file(args[0])
        if tool in {"pip", "pip3"} and args[:2] and args[0] == "install" and "-r" in args[:-1]:
            return self._check_file(args[args.index("-r") + 1])
        if tool.startswith("./"):
            return self._check_file(tool)
        return None

    def _check_file(self, name: str):
        path = Path(_normalize(self.root / name))
        if not path.is_relative_to(self.root) or exact_path(path, self.root):
            return None
        return "missing-file", f"{name} does not exist", self._similar_file(path)

    def _check_script(self, name: str):
        manifest = self.root / "package.json"
        if not manifest.is_file():
            return "missing-script", f'"{name}" needs a package.json, but there isn\'t one', ""
        try:
            scripts = json.loads(manifest.read_text(encoding="utf-8")).get("scripts", {})
        except (json.JSONDecodeError, AttributeError):
            return "missing-script", "package.json could not be read", ""
        if name in scripts or (name == "start" and (self.root / "server.js").is_file()):
            return None
        return "missing-script", f'package.json has no "{name}" script', did_you_mean(name, list(scripts))

    def _check_make(self, target: str):
        makefile = next((p for n in ("GNUmakefile", "makefile", "Makefile") if (p := self.root / n).is_file()), None)
        if makefile is None:
            return "missing-target", f'"make {target}" needs a Makefile, but there isn\'t one', ""
        text = makefile.read_text(encoding="utf-8", errors="replace")
        if re.search(r"^-?include\s|^[^\t#=]*%[^=]*:", text, re.M):
            return None  # Targets may come from another file or a pattern.
        targets = [t for line in text.splitlines() if (m := MAKE_TARGET.match(line)) for t in m[1].split()]
        if target in targets:
            return None
        return "missing-target", f'The Makefile has no "{target}" target', did_you_mean(target, targets)


def _normalize(path: Path) -> str:
    """Resolve ".." without following symlinks or changing letter case."""
    parts: list[str] = []
    for part in path.parts:
        if part == ".." and len(parts) > 1:
            parts.pop()
        elif part not in {".", ".."}:
            parts.append(part)
    return str(Path(*parts))


def _split(command: str) -> list[list[str]]:
    """Split "a && b | c" into the words of each separate command."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        words = list(lexer)
    except ValueError:
        return []  # unbalanced quotes, usually an example rather than a real command
    groups: list[list[str]] = [[]]
    for word in words:
        if word in SEPARATORS:
            groups.append([])
        elif groups[-1] or not re.match(r"^\w+=", word):  # skip VAR=value prefixes
            groups[-1].append(word)
    return [group for group in groups if group]
