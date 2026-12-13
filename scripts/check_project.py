#!/usr/bin/env python3
"""Checks a standalone page, embedded interface or slide deck built with Craft."""

from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from embedded import project_file
from preview import build_preview
from lib import MANIFEST, ROOT, VIEWPORTS, node, run

PLACEHOLDER = re.compile(r"\{\{[A-Z][A-Z0-9_]*\}\}")
CSS_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
CSS_IMPORT = re.compile(r"@import\s+(?:url\(\s*)?[\"']?([^\"')\s;]+)", re.I)
CSS_URL = re.compile(r"url\(\s*[\"']?([^\"')]+)[\"']?\s*\)", re.I)
WEB_DELIVERY = re.compile(r"<html\b[^>]*\bdata-craft-delivery=\"web\"")
# Attributes only the Craft catalogs carry. In a project they mean a copied catalog.
CATALOG_MARKUP = re.compile(r"\bdata-(?:catalog-example|component-doc|preview-code)\b")
CSS_CLASS = re.compile(r"\.(-?[_a-zA-Z][\w-]*)")
CRAFT_CSS = {"tokens.css", "theme.css", "base.css", "slides.css"}
# One definition for web delivery, shared with deck_probe.mjs: the hosts an
# https asset may come from, and the package CDNs that need a pinned version.
# pinnedPaths lists, per host, where the version must sit: on the package or
# repo segment of the path. {version} stands for versionPattern.
DELIVERY = MANIFEST["delivery"]
ALLOWED_HOSTS = set(DELIVERY["allowedHosts"])
PINNED_HOSTS = set(DELIVERY["pinnedHosts"])
PINNED_PATHS = {
    host: [re.compile(pattern.replace("{version}", DELIVERY["versionPattern"])) for pattern in patterns]
    for host, patterns in DELIVERY.get("pinnedPaths", {}).items()
}
# Resource hints open a connection and load nothing.
HINT_RELS = {"preconnect", "dns-prefetch"}


def pinned(host: str | None, path: str) -> bool:
    """True when the URL needs no pin or names an exact version where deck_probe.mjs expects it.

    A pinned host without path rules fails every path.
    """
    return host not in PINNED_HOSTS or any(pattern.search(path) for pattern in PINNED_PATHS.get(host, []))


VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class ProjectParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.assets: list[str] = []
        self.h1_count = 0
        self.interface = False
        self.slides = False
        self.classes: set[str] = set()
        self.styles: list[str] = []
        self.in_style = False
        self.slide_keys: list[str] = []
        # The opening tag of each <video>, as attributes. Comments never reach the parser's tags.
        self.videos: list[dict[str, str | None]] = []
        # Each .qr block: whether it holds <img> or <use>, and the paints of its modules.
        self.qr_blocks: list[dict] = []
        self.qr_depth: int | None = None
        self.depth = 0
        self.in_qr_style = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        classes = (values.get("class") or "").split()
        self.classes.update(classes)
        self.in_style = tag == "style"
        if tag == "h1":
            self.h1_count += 1
        if values.get("data-craft-layout") == "interface":
            self.interface = True
        if tag == "section" and "slide" in classes:
            self.slides = True
            if values.get("data-key") is not None:
                self.slide_keys.append(values["data-key"] or "")
        if tag == "video":
            self.videos.append(values)
        self.track_qr(tag, classes, values)
        hint = tag == "link" and bool(HINT_RELS & set((values.get("rel") or "").lower().split()))
        if tag == "link" and values.get("href") and not hint:
            self.assets.append(values["href"] or "")
        if tag in {"script", "img", "source", "video", "audio", "track", "iframe", "embed"} and values.get("src"):
            self.assets.append(values["src"] or "")
        if tag == "object" and values.get("data"):
            self.assets.append(values["data"] or "")
        if tag == "video" and values.get("poster"):
            self.assets.append(values["poster"] or "")
        if tag in {"img", "source"} and values.get("srcset"):
            self.assets.extend(
                candidate.strip().split()[0]
                for candidate in (values["srcset"] or "").split(",")
                if candidate.strip()
            )
        if values.get("style"):
            self.assets.extend(css_references(values["style"] or ""))

    def track_qr(self, tag: str, classes: list[str], values: dict[str, str | None]) -> None:
        # The .qr element itself counts as part of its block: <svg class="qr"
        # fill="currentColor"> paints its modules, and <img class="qr"> is an image.
        starts = self.qr_depth is None and "qr" in classes
        if starts:
            self.qr_blocks.append({"img": False, "use": False, "paints": []})
        if self.qr_depth is not None or starts:
            block = self.qr_blocks[-1]
            block["img"] |= tag == "img"
            block["use"] |= tag == "use"
            for name in ("fill", "stroke"):
                if values.get(name):
                    block["paints"].append(values[name].strip())
            block["paints"].extend(css_paints(values.get("style") or ""))
            self.in_qr_style = tag == "style"
        if tag in VOID_TAGS:
            return
        self.depth += 1
        if starts:
            self.qr_depth = self.depth

    def handle_endtag(self, tag: str) -> None:
        if tag == "style":
            self.in_style = False
            self.in_qr_style = False
        if tag in VOID_TAGS:
            return
        if self.qr_depth == self.depth:
            self.qr_depth = None
        self.depth -= 1

    def handle_data(self, data: str) -> None:
        if self.in_style:
            self.styles.append(data)
        if self.in_qr_style and self.qr_depth is not None:
            self.qr_blocks[-1]["paints"].extend(css_paints(data))


def project_index(path: Path) -> Path:
    index = project_file(path)
    assert index.is_file(), f"index.html not found: {index}"
    return index


def css_references(text: str) -> list[str]:
    source = CSS_COMMENT.sub("", text)
    return [*CSS_IMPORT.findall(source), *CSS_URL.findall(source)]


def validate_reference(root: Path, base: Path, value: str, origin: Path, web: bool = False) -> None:
    reference = value.strip()
    if not reference or reference.startswith("#"):
        return
    parsed = urlsplit(reference)
    if parsed.scheme in {"data", "blob"}:
        return
    if parsed.scheme or reference.startswith("//"):
        allowed = web and parsed.scheme == "https" and parsed.hostname in ALLOWED_HOSTS
        detail = "external asset not on the allowlist" if web else "external asset in a local project"
        assert allowed, f"{detail} in {origin.relative_to(root)}: {reference}"
        assert pinned(parsed.hostname, parsed.path), (
            f"unpinned CDN asset in {origin.relative_to(root)}: {reference}. "
            "Name an exact version, for example https://unpkg.com/lodash@4.17.21/lodash.min.js"
        )
        return
    relative = Path(unquote(parsed.path))
    assert not relative.is_absolute(), f"absolute asset path in {origin.relative_to(root)}: {reference}"
    target = (base / relative).resolve()
    assert target == root or root in target.parents, f"asset points outside the project folder in {origin.relative_to(root)}: {reference}"
    assert target.is_file(), f"broken local asset in {origin.relative_to(root)}: {reference}"


def css_classes(texts: list[str]) -> set[str]:
    return {name for text in texts for name in CSS_CLASS.findall(CSS_COMMENT.sub("", text))}


def check_modifiers(classes: set[str], craft: list[str], local: list[str]) -> None:
    """A Craft block with a modifier no stylesheet defines is a typo, such as notice--warning for notice--warn."""
    blocks = css_classes(craft)
    defined = blocks | css_classes(local)
    unknown = sorted(name for name in classes if "--" in name and name.split("--", 1)[0] in blocks and name not in defined)
    assert not unknown, f"modifier not defined in any stylesheet: {', '.join(unknown)}. Pick an existing one from the component reference"


def css_paints(text: str) -> list[str]:
    return re.findall(r"(?:fill|stroke)\s*:\s*([^;}\s]+)", CSS_COMMENT.sub("", text))


def check_qr_color(parser: ProjectParser) -> None:
    """QR modules take the color of the .qr border. Use an inline svg with currentColor, not <img> and not a hardcoded color."""
    for block in parser.qr_blocks:
        assert not block["img"], "the QR inside .qr must be an inline <svg> with currentColor, not <img>, or the module color will not match the border"
        if block["use"]:
            continue
        paints = [value for value in block["paints"] if value != "none"]
        assert paints and all(value == "currentColor" for value in paints), (
            "the QR inside .qr must paint its modules with currentColor so they match the border"
        )


SLIDE_SECTION = re.compile(r'<section\b[^>]*class="[^"]*\bslide\b[^"]*"[^>]*>(.*?)</section>', re.DOTALL)
CODE_BLOCK = re.compile(r"<(pre|code|script|style)\b.*?</\1>", re.DOTALL | re.IGNORECASE)
COUNT_VALUE = re.compile(r"<[^>]*\bdata-count\b[^>]*>([^<]*)<")
MOTION_QUERY = re.compile(r"prefers-reduced-motion")
MECHANICS = {"deck.js", "media.js"}


class _BulletItems(HTMLParser):
    """Counts the direct items of a .bullets list that have no data-n. Nested lists keep their own rule."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lists: list[bool] = []
        self.missing = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag in ("ul", "ol"):
            self.lists.append("bullets" in (values.get("class") or "").split())
        elif tag == "li" and self.lists and self.lists[-1] and "data-n" not in values:
            self.missing += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("ul", "ol") and self.lists:
            self.lists.pop()


def unnumbered_bullets(markup: str) -> int:
    parser = _BulletItems()
    parser.feed(markup)
    parser.close()
    return parser.missing


# The number deck.js animates in a data-count element, per language. These are
# the regular expressions of readCounter() in assets/slides/deck.js, with the
# same marks. In English a comma or a no-break space (U+00A0, U+202F) groups
# digits and a dot is the decimal mark. In other languages a space or a
# no-break space groups digits, and one comma or dot is the decimal mark.
RUNTIME_COUNT = {
    True: re.compile("-?\\d{1,3}(?:[,\u00a0\u202f]\\d{3})+(?:\\.\\d+)?|-?\\d+(?:\\.\\d+)?"),
    False: re.compile("-?\\d(?:[\\d \u00a0\u202f]*\\d)?(?:[.,]\\d+)?"),
}
RUNTIME_DECIMAL = {True: re.compile(r"\."), False: re.compile(r"[.,]")}
RUNTIME_GROUP = {True: re.compile("[,\u00a0\u202f]"), False: re.compile("[ \u00a0\u202f]")}
# What a reader takes for one number: digits joined by spaces, group marks or
# a decimal point. Each joint must sit between two digits, so the space in
# "12,400 users" or "1.5 s" ends the number.
WRITTEN_NUMBER = re.compile("\\d(?:\\d|[ \u00a0\u202f,.](?=\\d))*")


def check_counter(value: str, english: bool) -> None:
    """A counter must animate the number the reader sees, read the way deck.js reads it for the deck language."""
    written = WRITTEN_NUMBER.search(value)
    if not written:
        return
    token = written.group(0)
    shown = value.strip()
    sample = "12,400" if english else "12 400 with a no-break space"
    assert " " not in token, f'plain space in counter number "{shown}": write {sample}, or the number may wrap'
    runtime = RUNTIME_COUNT[english].search(value).group(0).lstrip("-")
    language = "an English deck" if english else "a deck whose lang is not English"
    assert runtime == token, (
        f'counter number "{shown}": in {language} deck.js animates only "{runtime}" of "{token}". '
        + ("Group thousands with a comma every three digits, for example 12,400" if english
           else "Group thousands with a no-break space, for example 12 400, and use one comma as the decimal mark")
    )
    if not english:
        assert not re.fullmatch(r"\d{1,3},\d{3}", token), (
            f'counter number "{shown}" reads as {token.replace(",", ".")} in {language}: the comma is the decimal mark. '
            f"For thousands write {sample}"
        )
    # The integer part ends at the decimal mark deck.js accepts for the language.
    integer = RUNTIME_DECIMAL[english].split(token, 1)[0]
    plain = RUNTIME_GROUP[english].sub("", integer)
    if len(plain) >= 5:
        assert integer != plain, f'counter number "{shown}" has no group separator: write {sample}'


def check_slide_sources(root: Path, index: Path, files: list[Path], parser: ProjectParser) -> None:
    """Deck rules that show in the source before any browser runs."""
    for path in files:
        if path.suffix in {".css", ".js"} and path.name not in MECHANICS and "vendor" not in path.parts:
            text = CSS_COMMENT.sub("", path.read_text(encoding="utf-8"))
            assert not MOTION_QUERY.search(text), (
                f"prefers-reduced-motion in {path.relative_to(root)}: the deck turns motion off with one policy. "
                "Write the rule for :root[data-motion-state=\"on\"] or keep the animation, base.css removes it"
            )
    document = index.read_text(encoding="utf-8")
    # Each clip takes a hardware decoder on page load, and a phone has only a
    # few. media.js loads clips within the warm-up radius.
    eager = [video for video in parser.videos if (video.get("preload") or "").strip().lower() != "none"]
    assert not eager, (
        f"video without preload=\"none\" ({len(eager)}): on load all clips would grab the phone decoders at once. "
        "media.js loads the open page and its neighbors"
    )
    lang = re.search(r'<html\b[^>]*\blang=["\']([^"\']*)', document, re.I)
    english = not lang or not lang.group(1) or lang.group(1).lower().startswith("en")
    for body in SLIDE_SECTION.findall(document):
        visible = CODE_BLOCK.sub("", body)
        assert not unnumbered_bullets(visible), (
            "a .bullets item without data-n leaves an empty number column. "
            "Number the items for a spoken order, or use .plain-list for equal points"
        )
        assert not re.search(r"<br\s*/?>", visible, re.I), (
            "manual <br> inside a slide: let the browser wrap lines, or text-wrap produces ragged lines. "
            "Use code lines or separate list items instead of breaks"
        )
        for value in COUNT_VALUE.findall(body):
            check_counter(html.unescape(value), english)
    numeric = [key for key in parser.slide_keys if re.fullmatch(r"\d+", key)]
    assert not numeric, (
        f'data-key="{numeric[0]}" is digits only: deck.js reads #{numeric[0]} as a page number, '
        f"so the link opens the wrong slide. Add a letter, for example q{numeric[0]}"
    )


def check_static(index: Path, resource_root: Path | None = None) -> str:
    root = index.parent
    resources = resource_root.expanduser().resolve() if resource_root else root
    assert resources == root or resources in root.parents, "the resource folder must contain the project under check"
    project_files = [path for path in root.rglob("*") if path.is_file() and path.suffix in {".html", ".css", ".js"}]
    web = bool(WEB_DELIVERY.search(index.read_text(encoding="utf-8")))
    html_parsers: dict[Path, ProjectParser] = {}
    # The catalogs are checked from their package root with --resource-root.
    catalog = resources / "catalog" in (root, *root.parents)
    for path in project_files:
        text = path.read_text(encoding="utf-8")
        match = PLACEHOLDER.search(text)
        assert not match, f"unfilled placeholder {match.group(0)} in {path.relative_to(root)}"
        if path.suffix == ".html" and not catalog:
            match = CATALOG_MARKUP.search(text)
            assert not match, f"catalog markup {match.group(0)} in {path.relative_to(root)}: the catalog is a reference, not a starter. Scaffold a project and add fragments with compose.py"
        if path.suffix == ".html":
            parser = ProjectParser()
            parser.feed(text)
            html_parsers[path] = parser
            for value in parser.assets:
                validate_reference(resources, path.parent, value, path, web)
            # A <style> block resolves url() against its own HTML file, like an inline style.
            for block in parser.styles:
                for value in css_references(block):
                    validate_reference(resources, path.parent, value, path, web)
        elif path.suffix == ".css":
            for value in css_references(text):
                validate_reference(resources, path.parent, value, path, web)

    parser = html_parsers[index]
    assert parser.h1_count == 1, f"expected one h1, found: {parser.h1_count}"
    stylesheets = [
        (index.parent / unquote(urlsplit(value).path)).resolve()
        for value in parser.assets
        if value.split("?", 1)[0].endswith(".css") and not urlsplit(value).scheme and not value.startswith("//")
    ]
    sheets = {path: path.read_text(encoding="utf-8") for path in stylesheets if path.is_file()}
    check_modifiers(
        parser.classes,
        [text for path, text in sheets.items() if path.name in CRAFT_CSS],
        [text for path, text in sheets.items() if path.name not in CRAFT_CSS] + parser.styles,
    )
    assert parser.interface != parser.slides, "cannot tell the Craft format for sure"
    if parser.slides:
        check_qr_color(parser)
        check_slide_sources(root, index, project_files, parser)
    return "interface" if parser.interface else "slides"


def page_check(indexes: list[Path], surface: str, pdf: bool = False) -> list[dict]:
    """Runs page_check.mjs on several pages in one Chromium session."""
    command: list[str | Path] = [node(), ROOT / "scripts/page_check.mjs", *indexes, "--surface", surface]
    command += ["--viewports", ",".join(f"{width}x{height}" for width, height in VIEWPORTS)]
    if pdf:
        command.append("--pdf")
    result = subprocess.run([str(part) for part in command], cwd=ROOT, text=True, capture_output=True)
    if result.returncode != 0:
        raise AssertionError(f"the browser check did not run: {(result.stderr or result.stdout).strip()[-600:]}")
    results = json.loads(result.stdout)
    assert len(results) == len(indexes), "Chromium returned an incomplete check result"
    for result in results:
        assert len(result["viewports"]) == len(VIEWPORTS) and all("scroll" in item for item in result["viewports"]), "Chromium returned an incomplete check result"
    return results


def probe_all(index: Path, surface: str) -> list[dict]:
    """Checks every test viewport of one page in one Chromium run."""
    return page_check([index], surface)[0]["viewports"]


VISUAL_CHECKS = {
    "doubleBorders": "double borders on shared edges",
    "pageTabs": "tabs under the header without .tabs--page or not full width",
    "overlaps": "text overlaps other text",
    "outside": "text overflows its block",
    "clipped": "text clipped by container",
    "tiny": "text smaller than 12 px",
    "headingScale": "a lower heading is larger than the h1: the page title must be the h1",
    "stuck": "a heading sits on the block under it with no gap: a broader selector may have reset that block's margin",
    "contrast": "text contrast below WCAG AA",
    "smallTargets": "tap target smaller than 24 px",
}


def check_viewports(results: list[dict], surface: str) -> None:
    for (width, _), result in zip(VIEWPORTS, results):
        assert result["viewport"] == width, f"Chromium opened the {width}px test viewport at {result['viewport']}px wide"
        assert result["scroll"] <= width, f"horizontal overflow at {width}px: {result['scroll']}px > {width}px"
        assert result["spill"] == 0, f"control panel runs past the edge at {width}px by {result['spill']}px"
        assert result["unnamed"] == 0, f"controls without an accessible name: {result['unnamed']}"
        assert result["jumps"] == 0, f"skipped heading levels: {result['jumps']}"
        if surface == "slides" or result["shell"]:
            assert result["themeChanged"], "theme switching does not work"
        if surface == "interface":
            for key, message in VISUAL_CHECKS.items():
                assert result[f"{key}Count"] == 0, f"{message} at {width}px ({result[f'{key}Count']}): {'; '.join(result[key])}"
        if surface == "slides":
            assert result["slides"] > 0 and result["undeclared"] == 0 and result["active"] == 1, "slide deck contract broken"


def check_browser(index: Path, surface: str, full: bool = False) -> None:
    """Page in one Chromium session: three widths, both themes, and with full the PDF."""
    result = page_check([index], surface, pdf=full)[0]
    check_viewports(result["viewports"], surface)
    if full:
        assert result["pdfBytes"] and result["pdfBytes"] > 5_000, "PDF printing failed"


# What each level walks in a deck. render is the default: every state in its
# final frame at three widths and on a phone. full adds the light theme,
# the control panel, motion, deep links, video and both PDFs.
DECK_PASSES = {
    "render": "viewports,frames,phone",
    "full": "viewports,frames,light,phone,panel,motion,navigation,video,print",
}


class DeckTargetParser(HTMLParser):
    """Reads data-target from the first .deck element; comments are skipped."""

    def __init__(self) -> None:
        super().__init__()
        self.target: str | None = None
        self.found = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if not self.found and "deck" in (values.get("class") or "").split():
            self.found = True
            self.target = values.get("data-target")


def deck_viewports(index: Path) -> tuple[tuple[int, int], ...]:
    """A deck marked data-target="desktop" is shown from a computer: no phone widths."""
    parser = DeckTargetParser()
    parser.feed(index.read_text(encoding="utf-8"))
    return VIEWPORTS[:1] if parser.target == "desktop" else VIEWPORTS


def check_deck(index: Path, level: str = "full", shots: Path | None = None, only: str | None = None) -> dict:
    """Walks deck states in one Chromium session; the level picks the passes."""
    viewports = deck_viewports(index)
    passes = DECK_PASSES[level] if len(viewports) > 1 else ",".join(name for name in DECK_PASSES[level].split(",") if name != "phone")
    command: list[str | Path] = [node(), ROOT / "scripts/deck_probe.mjs", index, "--passes", passes]
    command += ["--viewports", ",".join(f"{width}x{height}" for width, height in viewports)]
    if shots:
        command += ["--shots", shots]
    if only:
        command += ["--only", only]
    # deck_probe.mjs prints the report in any case. It exits with 1 when the
    # deck has errors and with 2 when the probe itself could not run.
    try:
        output = run(*command).stdout
        errors = ""
    except subprocess.CalledProcessError as failure:
        output = failure.stdout if failure.returncode in (1, 2) else ""
        errors = failure.stderr or ""
        if not output:
            raise AssertionError(f"the deck probe did not run: {(failure.stderr or failure.stdout or '').strip()[-600:]}") from None
    # A crash can print a stack trace instead of the report. Show both
    # streams as a check failure, not as a Python traceback.
    try:
        report = json.loads(output)
    except json.JSONDecodeError:
        raise AssertionError(
            f"the deck probe printed no JSON report.\nstdout: {output.strip()[-600:]}\nstderr: {errors.strip()[-600:]}"
        ) from None
    for item in report["warnings"]:
        print(f"! {format_issue(item)}")
    if report["errors"]:
        lines = "\n".join(f"  {format_issue(item)}" for item in report["errors"])
        raise AssertionError(f"the deck failed the state check ({len(report['errors'])}):\n{lines}")
    check_viewports(report["viewports"], "slides")
    return report


def format_issue(item: dict) -> str:
    place = []
    if item.get("page"):
        place.append(f"p. {item['page']}")
    if item.get("key"):
        step = f"/{item['step']}" if item.get("step") else ""
        place.append(f"#{item['key']}{step}")
    prefix = f"[{', '.join(place)}] " if place else ""
    return f"{prefix}{item['message']}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="Project folder, index.html or content.html")
    level = parser.add_mutually_exclusive_group()
    level.add_argument("--static-only", action="store_true", help="Contracts only: sources and resources, no browser")
    level.add_argument("--full", action="store_true", help="Everything: also PDF; for a deck also motion, video, panel, light theme and deep links")
    parser.add_argument("--resource-root", type=Path, help="Root of the standalone package when the catalog sits deeper than the assets")
    parser.add_argument("--shots", type=Path, help="Deck: save a screenshot of each state to this folder")
    parser.add_argument("--report", type=Path, help="Deck: save the JSON report of the state pass")
    parser.add_argument("--only", help="Deck: walk only these slide keys, comma-separated; deck-wide comparisons wait for a full run. With --full, the PDF, motion, video and navigation passes still cover the whole deck")
    args = parser.parse_args()

    try:
        run_checks(args)
    except AssertionError as failure:
        raise SystemExit(f"Error: {failure}") from None


def run_checks(args: argparse.Namespace) -> None:
    index = project_index(args.project)
    assert not (args.only and args.static_only), "--only walks deck pages in Chromium; it does nothing with --static-only"
    if index.name == "content.html":
        assert not args.only, "--only works on a deck only"
        with tempfile.TemporaryDirectory(prefix="craft-check-") as folder:
            try:
                preview = build_preview(index, Path(folder))
            except (OSError, ValueError) as error:
                raise AssertionError(str(error)) from error
            check_static(preview)
            if not args.static_only:
                check_browser(preview, "interface", full=args.full)
        print(f"✓ embedded content checked in a temporary host: {index}")
        return
    surface = check_static(index, args.resource_root)
    assert not args.only or surface == "slides", "--only works on a deck only"
    print(f"✓ static contracts: {surface}")
    if args.static_only:
        print(f"Done: contracts checked, browser skipped: {index}")
        return
    level = "full" if args.full else "render"
    if surface == "slides":
        report = check_deck(index, level, args.shots, args.only)
        if args.report:
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        widths = ", ".join(str(width) for width, _ in deck_viewports(index))
        print(f"✓ Chromium: {widths} px, theme and accessibility")
        line = f"✓ deck states: {len(report['pages'])} pages, {report['sources']} slides"
        if args.only:
            line += f", walked only {args.only}; deck-wide comparisons need a run without --only"
        if report["pdf"]:
            line += f", PDF {report['pdf']['steps']} and {report['pdf']['final']} pages"
        print(line)
    else:
        check_browser(index, surface, full=args.full)
        *rest, last = [str(width) for width, _ in VIEWPORTS]
        widths = f"{', '.join(rest)} and {last}" if rest else last
        print(f"✓ Chromium: {widths} px, theme, accessibility" + (" and PDF" if args.full else ""))
    if args.full:
        print(f"Done: Craft project is valid: {index}")
    else:
        print(f"Done: Craft project renders correctly: {index}. Before handing it over, run with --full")


if __name__ == "__main__":
    main()
