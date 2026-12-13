"""Contract for a portable interface root shared by compose and preview."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path


def project_file(path: Path) -> Path:
    target = path.expanduser().resolve()
    if not target.is_dir():
        return target
    if (target / "content.html").is_file() and not (target / "index.html").exists():
        return target / "content.html"
    return target / "index.html"


class Content(HTMLParser):
    """Read one explicit root without serializing or rewriting the author's HTML."""

    def __init__(self, source: str) -> None:
        super().__init__()
        self.name = ""
        self.lang = "en"
        self.ids: set[str] = set()
        self.has_title = False
        self.stack: list[str] = []
        self.source = source
        self.feed(source)
        self.close()
        if not self.name or self.stack:
            raise ValueError("expected one closed root with data-craft-content")

    def handle_decl(self, decl: str) -> None:
        raise ValueError("the host owns the doctype")

    def handle_data(self, data: str) -> None:
        if not self.stack and data.strip():
            raise ValueError("text outside the content root")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if not self.stack:
            if self.name or tag not in {"article", "section", "div"}:
                raise ValueError("use a single article, section or div as the content root")
            self.name = values.get("data-craft-content") or ""
            if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]*", self.name):
                raise ValueError("data-craft-content needs a unique name starting with a letter")
            self.lang = values.get("lang") or "en"
        elif "data-craft-content" in values:
            raise ValueError("nested content roots are not supported")
        if tag in {"html", "head", "body", "main", "base", "link", "meta", "script", "style"}:
            raise ValueError(f"keep <{tag}> outside content.html")
        if "data-craft-shell" in values or "data-theme-toggle" in values or "data-theme" in values:
            raise ValueError("the host owns the shell and theme")
        if tag == "h1":
            if self.has_title:
                raise ValueError("multiple h1 headings in content.html")
            self.has_title = True
        if identifier := values.get("id"):
            if identifier in self.ids:
                raise ValueError(f"duplicate id in content.html: {identifier}")
            self.ids.add(identifier)
        if tag not in {"area", "br", "col", "embed", "hr", "img", "input", "source", "track", "wbr"}:
            self.stack.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        depth = len(self.stack)
        self.handle_starttag(tag, attrs)
        if len(self.stack) > depth:
            if not depth:
                raise ValueError("the content root needs an explicit closing tag")
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if len(self.stack) == 1:
            line, column = self.getpos()
            self.close_offset = sum(len(part) + 1 for part in self.source.split("\n", line - 1)[:-1]) + column
        if not self.stack or self.stack.pop() != tag:
            raise ValueError(f"unexpected </{tag}> in content.html, use explicit closing tags")
