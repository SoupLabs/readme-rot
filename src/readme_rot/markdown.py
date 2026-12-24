"""Pull the checkable pieces out of a Markdown file.

This is not a full Markdown parser. It only finds links, headings and shell
commands, and it keeps the line number of each one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

FENCE = re.compile(r"^\s*(`{3,}|~{3,})\s*([\w+-]*)")
CODE_SPAN = re.compile(r"(`+)(?!`)(.+?)(?<!`)\1(?!`)")
# [text](target "title"), where the target may be wrapped in <angle brackets>.
INLINE_LINK = re.compile(r"\]\(\s*(?:<([^>]+)>|((?:[^\s()]|\([^\s()]*\))+))(?:\s+[\"'(][^)]*)?\s*\)")
REFERENCE = re.compile(r"^\s{0,3}\[[^\]^][^\]]*\]:\s+<?([^\s>]+)>?")
HTML_LINK = re.compile(r"<(?:a|img|source|video)\b[^>]*?\b(?:href|src)\s*=\s*[\"']([^\"']+)[\"']", re.I)
HTML_ID = re.compile(r"\b(?:id|name)\s*=\s*[\"']([^\"']+)[\"']", re.I)
HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")
UNDERLINE = re.compile(r"^\s{0,3}(=+|-{2,})\s*$")
IGNORE = re.compile(r"<!--\s*readme-rot:\s*ignore\s*-->", re.I)
SHELL = {"sh", "bash", "shell", "zsh", "console", "shell-session", "terminal"}


@dataclass(frozen=True)
class Item:
    line: int
    text: str


@dataclass
class Document:
    links: list[Item] = field(default_factory=list)
    commands: list[Item] = field(default_factory=list)
    anchors: set[str] = field(default_factory=set)


def slugify(heading: str) -> str:
    """Turn a heading into the anchor GitHub gives it."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", heading)  # keep link text only
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"[^\w\- ]", "", text.strip().lower())
    return text.replace(" ", "-")


def parse(source: str) -> Document:
    doc = Document()
    seen: dict[str, int] = {}
    fence: str | None = None
    is_shell = False
    pending = ""  # a command continued with a backslash
    ignore_next = False
    previous = ""

    def add_heading(text: str) -> None:
        slug = slugify(text)
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        doc.anchors.add(f"{slug}-{count}" if count else slug)

    for number, line in enumerate(source.splitlines(), start=1):
        marker = FENCE.match(line)
        if fence is not None:
            closes = marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2]
            if closes:
                fence, pending = None, ""
                ignore_next = False
            elif is_shell and not ignore_next:
                text = pending + line.strip()
                if text.endswith("\\"):
                    pending = text[:-1]
                    continue
                pending = ""
                text = re.sub(r"^[$>]\s+", "", text)
                if text and not text.startswith("#"):
                    doc.commands.append(Item(number, text))
            continue
        if marker:
            fence, is_shell = marker[1], marker[2].lower() in SHELL
            continue

        # An ignore comment covers its own line, or the next line or block if it stands alone.
        if IGNORE.search(line):
            ignore_next = not IGNORE.sub("", line).strip()
            continue
        if not line.strip():
            previous = ""
            continue

        doc.anchors.update(HTML_ID.findall(line))
        if heading := HEADING.match(line):
            add_heading(heading[1])
        elif UNDERLINE.match(line) and previous:
            add_heading(previous)
        previous = line.strip()

        if ignore_next:
            ignore_next = False
            continue
        prose = CODE_SPAN.sub("", line)
        for match in INLINE_LINK.finditer(prose):
            doc.links.append(Item(number, match[1] or match[2]))
        if reference := REFERENCE.match(prose):
            doc.links.append(Item(number, reference[1]))
        doc.links.extend(Item(number, target) for target in HTML_LINK.findall(prose))
    return doc
