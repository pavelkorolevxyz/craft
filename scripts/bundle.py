#!/usr/bin/env python3
"""Packs a Craft project into one HTML file with no external or local dependencies.

Stylesheets, scripts, icons, images and the fonts the stylesheets load go
into the file. Links to other pages, mailto: and #anchors stay as they are.
A local asset the bundle cannot inline (video, srcset, a preload) stops it
with a message instead of leaving a broken reference.

A @font-face with a unicode-range is left out when no character of the
document falls into that range, so a page with no Cyrillic text does not
carry the Cyrillic fonts. Text that appears only at runtime from outside
the page then falls back to a system font.
"""

from __future__ import annotations

import argparse
import base64
import re
import secrets
from html import escape, unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

MIME = {
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".gif": "image/gif",
    ".ico": "image/x-icon",
}
# Attributes that load an asset. href counts only on the SVG tags below and
# on <link>, so page links and mailto: are never touched.
ASSET_ATTRIBUTES = {"src", "srcset", "poster", "data"}
SVG_ASSET_TAGS = {"use", "image", "feimage"}
ICON_RELATIONS = {"icon", "apple-touch-icon", "mask-icon"}
# A <link> with one of these relations loads a file the bundle does not inline.
ASSET_RELATIONS = {"preload", "modulepreload", "prefetch", "manifest"}
REMOTE_SCHEMES = {"http", "https", "data", "blob", "about"}

CSS_URL = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^"'()\s]*))\s*\)""", re.I)
FONT_FACE = re.compile(r"@font-face\s*\{[^{}]*\}", re.I)
UNICODE_RANGE = re.compile(r"unicode-range\s*:\s*([^;}]+)", re.I)
SCRIPT_END = re.compile(r"</(script)", re.I)
# A module that imports a local file cannot run from a data: URL or inline.
LOCAL_IMPORT = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(?\s*)["'](?:\.{0,2}/)""")


def fail(message: str) -> None:
    raise SystemExit(f"bundle.py: {message}")


def is_local(reference: str) -> bool:
    parsed = urlsplit(reference)
    return not parsed.scheme and not reference.startswith(("#", "//"))


def check_remote(reference: str, where: str) -> None:
    """Stops on a file: URL or another scheme that does not work in a shared file."""
    scheme = urlsplit(reference).scheme.lower()
    if scheme and scheme not in REMOTE_SCHEMES:
        fail(f"{where} uses a {scheme}: URL that will not open on another machine")


def resolve(base: Path, reference: str, where: str) -> Path:
    target = (base / unquote(urlsplit(reference).path)).resolve()
    if not target.is_file():
        fail(f"asset not found: {reference} (in {where})")
    return target


def data_uri(path: Path, mime: str | None = None) -> str:
    mime = mime or MIME.get(path.suffix.lower())
    if not mime:
        fail(f"unknown asset type, cannot inline: {path.name}")
    payload = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{payload}"


def strip_css_comments(text: str) -> str:
    """Removes /* */ comments outside strings and unquoted url(). Keeps /*! notices."""
    out: list[str] = []
    index, length = 0, len(text)
    while index < length:
        char = text[index]
        if char in "\"'":
            end = index + 1
            while end < length and text[end] != char:
                end += 2 if text[end] == "\\" else 1
            out.append(text[index:end + 1])
            index = end + 1
        elif text.startswith("/*", index) and not text.startswith("/*!", index):
            end = text.find("*/", index + 2)
            index = length if end < 0 else end + 2
        elif text[index:index + 4].lower() == "url(" and text[skip_space(text, index + 4):][:1] not in {"\"", "'"}:
            end = text.find(")", index)
            end = length if end < 0 else end + 1
            out.append(text[index:end])
            index = end
        else:
            out.append(char)
            index += 1
    return "".join(out)


def skip_space(text: str, index: int) -> int:
    while index < len(text) and text[index] in " \t\n\r\f":
        index += 1
    return index


def srcset_urls(value: str) -> list[str]:
    """The URLs of a srcset, split the way browsers do.

    A URL runs to the next whitespace, so a data: URL keeps its comma. The
    descriptors after it run to the next comma outside parentheses.
    """
    urls: list[str] = []
    index, length = 0, len(value)
    while index < length:
        while index < length and (value[index] in " \t\n\r\f" or value[index] == ","):
            index += 1
        if index >= length:
            break
        start = index
        while index < length and value[index] not in " \t\n\r\f":
            index += 1
        url = value[start:index]
        if url.endswith(","):
            url = url.rstrip(",")
        else:
            depth = 0
            while index < length and (value[index] != "," or depth):
                depth += {"(": 1, ")": -1}.get(value[index], 0)
                index += 1
        if url:
            urls.append(url)
    return urls


def code_points(value: str) -> tuple[int, int]:
    value = value.strip().upper().removeprefix("U+")
    if "-" in value:
        low, high = value.split("-", 1)
        return int(low, 16), int(high, 16)
    return int(value.replace("?", "0"), 16), int(value.replace("?", "F"), 16)


class Bundle:
    """The font faces of one document, waiting until its text is known."""

    def __init__(self, source: str) -> None:
        self.fonts: list[tuple[str, list[tuple[int, int]]]] = []
        # A font face waits in the output as a comment with a token picked for
        # this run, so text of the page that looks like a slot is left alone.
        token = secrets.token_hex(8)
        while token in source:
            token = secrets.token_hex(8)
        self.slot = re.compile(rf"/\*craft-font-face:{token}:(\d+)\*/")
        self.token = token

    def css(self, text: str, base: Path, where: str, *, keep_fonts: bool = False) -> str:
        """Inlines local url() references. Font faces wait for the whole document."""

        def replace(match: re.Match[str]) -> str:
            reference = next(group for group in match.groups() if group is not None)
            if not reference or not is_local(reference):
                check_remote(reference, where)
                return match.group(0)
            return f'url("{data_uri(resolve(base, reference, where))}")'

        def font(match: re.Match[str]) -> str:
            block = match.group(0)
            ranges = UNICODE_RANGE.search(block)
            if not ranges:
                return CSS_URL.sub(replace, block)
            try:
                spans = [code_points(part) for part in ranges.group(1).split(",") if part.strip()]
            except ValueError:
                return CSS_URL.sub(replace, block)
            self.fonts.append((CSS_URL.sub(replace, block), spans))
            return f"/*craft-font-face:{self.token}:{len(self.fonts) - 1}*/"

        if keep_fonts:
            return CSS_URL.sub(replace, text)
        return CSS_URL.sub(replace, FONT_FACE.sub(font, text))

    def stylesheet(self, text: str, base: Path, where: str) -> str:
        """A linked stylesheet or a <style> block, with comments gone and url() inlined."""
        text = strip_css_comments(text)
        if re.search(r"@import\b", text, re.I):
            fail(f"@import is not supported: {where}")
        if "</style" in text.lower():
            fail(f"CSS cannot be inlined as is, it contains </style: {where}")
        return self.css(text, base, where)

    def finish(self, html: str) -> str:
        """Puts back the font faces whose characters the document uses."""
        # Character references such as &#1046; count as the characters they
        # stand for. Unescaping the whole page also covers attribute values.
        used = {ord(char) for char in unescape(self.slot.sub("", html)) if ord(char) > 0x7F}
        # Every document has ASCII text, and the latin faces carry it.
        used.update(range(0x20, 0x7F))

        def restore(match: re.Match[str]) -> str:
            block, spans = self.fonts[int(match.group(1))]
            if not any(low <= point <= high for point in used for low, high in spans):
                return ""
            return block

        return self.slot.sub(restore, html)


class Rewriter(HTMLParser):
    """Finds the tags to rewrite and their places in the source."""

    def __init__(self, source: str) -> None:
        super().__init__(convert_charrefs=True)
        self.source = source
        self.lines = [0] + [index + 1 for index, char in enumerate(source) if char == "\n"]
        # (start, end, tag, attributes, raw start tag)
        self.tags: list[tuple[int, int, str, list[tuple[str, str | None]], str]] = []
        self.ends: list[tuple[int, int, str]] = []

    def here(self) -> int:
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        raw = self.get_starttag_text() or ""
        start = self.here()
        self.tags.append((start, start + len(raw), tag, attrs, raw))

    handle_startendtag = handle_starttag

    def handle_endtag(self, tag: str) -> None:
        start = self.here()
        end = self.source.find(">", start)
        self.ends.append((start, len(self.source) if end < 0 else end + 1, tag))


def start_tag(tag: str, attrs: list[tuple[str, str | None]], raw: str) -> str:
    parts = [tag] + [name if value is None else f'{name}="{escape(value, quote=True)}"' for name, value in attrs]
    return f"<{' '.join(parts)}{' />' if raw.rstrip().endswith('/>') else '>'}"


def inline_script(attrs: list[tuple[str, str | None]], body: str) -> str:
    # </script in any case would end the element early.
    body = SCRIPT_END.sub(r"<\\/\1", body)
    return f"{start_tag('script', attrs, '')}\n{body}\n</script>"


def describe(name: str, value: str) -> str:
    return f'{name}="{value}"'


def bundle(index: Path) -> str:
    base = index.parent
    source = index.read_text(encoding="utf-8")
    parser = Rewriter(source)
    parser.feed(source)
    parser.close()
    state = Bundle(source)
    edits: list[tuple[int, int, str]] = []
    ends = sorted(parser.ends)

    def element_end(tag: str, after: int) -> tuple[int, int]:
        for start, end, name in ends:
            if name == tag and start >= after:
                return start, end
        fail(f"<{tag}> at offset {after} has no closing tag")
        raise AssertionError  # unreachable

    for start, end, tag, attrs, raw in parser.tags:
        values = {name: value or "" for name, value in attrs}
        where = raw if len(raw) < 200 else raw[:200] + "..."

        if tag == "style":
            close, _ = element_end("style", end)
            edits.append((end, close, state.stylesheet(source[end:close], base, "<style>")))
            continue

        changed = list(attrs)
        if values.get("style"):
            inlined = state.css(values["style"], base, where, keep_fonts=True)
            if inlined != values["style"]:
                changed = [(name, inlined if name == "style" else value) for name, value in changed]

        if tag == "link" and values.get("href"):
            reference = values["href"]
            relations = set(values.get("rel", "").lower().split())
            if is_local(reference):
                if "stylesheet" in relations:
                    path = resolve(base, reference, where)
                    css = state.stylesheet(path.read_text(encoding="utf-8"), path.parent, path.name)
                    media = f' media="{escape(values["media"], quote=True)}"' if values.get("media") else ""
                    edits.append((start, end, f"<style{media}>\n{css}</style>"))
                    continue
                if relations & ICON_RELATIONS:
                    uri = data_uri(resolve(base, reference, where))
                    changed = [(name, uri if name == "href" else value) for name, value in changed]
                elif relations & ASSET_RELATIONS:
                    fail(f"<link rel=\"{values.get('rel')}\"> loads a local file the bundle cannot inline: {where}")
            elif relations & (ASSET_RELATIONS | ICON_RELATIONS | {"stylesheet"}):
                check_remote(reference, where)

        elif tag == "script" and values.get("src"):
            reference = values["src"]
            if not is_local(reference):
                check_remote(reference, where)
            else:
                body = resolve(base, reference, where).read_text(encoding="utf-8")
                close, close_end = element_end("script", end)
                rest = [(name, value) for name, value in changed if name != "src"]
                kind = values.get("type", "").strip().lower()
                if kind == "module":
                    if LOCAL_IMPORT.search(body):
                        fail(f"the module imports local files, which the bundle cannot follow: {where}")
                    edits.append((start, close_end, inline_script(rest, body)))
                elif "defer" in values or "async" in values:
                    # An inline script ignores defer and async. A data: URL keeps
                    # the script external, so it still runs when the page asks.
                    uri = "data:text/javascript;base64," + base64.b64encode(body.encode("utf-8")).decode("ascii")
                    attributes = [(name, uri if name == "src" else value) for name, value in changed]
                    edits.append((start, close_end, f"{start_tag('script', attributes, '')}</script>"))
                else:
                    edits.append((start, close_end, inline_script(rest, body)))
                continue

        elif tag == "img" and values.get("src"):
            reference = values["src"]
            if is_local(reference):
                uri = data_uri(resolve(base, reference, where))
                changed = [(name, uri if name == "src" else value) for name, value in changed]
            else:
                check_remote(reference, where)

        # Whatever loads an asset and is still local cannot be inlined.
        for name, value in changed:
            asset = name in ASSET_ATTRIBUTES or (tag in SVG_ASSET_TAGS and name in {"href", "xlink:href"})
            if not asset or not value:
                continue
            if tag == "img" and name == "src":
                continue
            candidates = srcset_urls(value) if name == "srcset" else [value]
            for candidate in candidates:
                if is_local(candidate):
                    fail(f"local asset left over, the bundle cannot inline {describe(name, value)} in {where}")
                check_remote(candidate, where)

        if changed != list(attrs):
            edits.append((start, end, start_tag(tag, changed, raw)))

    output: list[str] = []
    position = 0
    for start, end, text in sorted(edits):
        if start < position:
            fail(f"overlapping tags near offset {start}")
        output.append(source[position:start])
        output.append(text)
        position = end
    output.append(source[position:])
    return state.finish("".join(output))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project", type=Path, help="Project folder or path to index.html")
    parser.add_argument("--output", type=Path, help="Output file. Defaults to index.single.html next to the project")
    args = parser.parse_args()

    target = args.project.expanduser().resolve()
    index = target / "index.html" if target.is_dir() else target
    if not index.is_file():
        fail(f"index.html not found: {index}")
    output = (args.output or index.with_name("index.single.html")).expanduser().resolve()
    if output == index:
        fail("output must not overwrite the source index.html")

    output.write_text(bundle(index), encoding="utf-8")
    size = output.stat().st_size
    print(f"Built standalone file: {output} ({size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
