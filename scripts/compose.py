#!/usr/bin/env python3
"""Adds a parameterized Craft fragment to an existing local project."""

from __future__ import annotations

import argparse
import html as html_module
import math
import re
import shutil
import tempfile
from pathlib import Path

from embedded import Content, project_file
from lib import MANIFEST, ROOT


class ComposeError(ValueError):
    """Bad input or bad project structure."""


# The one list of placeholder kinds. check.py validates the manifest against it
# and references/extending.md describes each kind. A list of names in the
# manifest is one more kind: exactly one of those class or mode names.
PLACEHOLDER_KINDS = {
    "text": "escaped text",
    "html": "semantic markup passed explicitly",
    "id": "an element id",
    "number": "a number for a counter or a CSS parameter",
    "token": "one safe class or mode name",
    "note": "optional text in its own element: left out, the element goes too",
}
PLACEHOLDER = re.compile(r"\{\{([A-Z][A-Z0-9_]*)\}\}")
CATALOG_PAGE = "catalog/slides/index.html"
PAGE_HEADERS = {"page-head", "workspace-head"}


def fill_placeholders(template: str, values: dict[str, str]) -> str:
    """Fills every placeholder in one pass over the template.

    A value is never scanned again, so a title that names another slot in double
    braces stays that literal text instead of pulling in another slot's markup."""
    return PLACEHOLDER.sub(lambda match: values.get(match.group(1), match.group(0)), template)


def project_index(path: Path) -> Path:
    index = project_file(path)
    if not index.is_file():
        raise ComposeError(f"index.html not found: {index}")
    return index


def detect_surface(document: str) -> str:
    interface = 'data-craft-layout="interface"' in document or bool(
        re.search(r"<(?:article|section|div)\b[^>]*\sdata-craft-content\s*=", document, re.I)
    )
    slides = bool(re.search(r'class="[^"]*\bslides\b', document))
    if interface == slides:
        raise ComposeError("cannot tell the project format for sure")
    return "interface" if interface else "slides"


def parse_assignments(values: list[str], option: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for value in values:
        if "=" not in value:
            raise ComposeError(f"{option}: expected NAME=VALUE")
        name, content = value.split("=", 1)
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", name):
            raise ComposeError(f"{option}: invalid name {name}")
        if name in result:
            raise ComposeError(f"{option}: value {name} passed twice")
        result[name] = content
    return result


def validate_value(name: str, kind, value: str) -> str:
    if isinstance(kind, list):
        # A fixed set of class or mode names: anything else would render unstyled.
        if value not in kind:
            raise ComposeError(f"{name}: expected one of {', '.join(kind)}")
        return value
    if kind == "html":
        return value
    if kind == "note":
        kind = "text"
    if kind == "id" and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.:-]*", value):
        raise ComposeError(f"{name}: invalid HTML id")
    if kind == "number":
        try:
            number = float(value)
        except ValueError as error:
            raise ComposeError(f"{name}: expected a number") from error
        if not math.isfinite(number):
            raise ComposeError(f"{name}: expected a finite number")
    if kind == "token" and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", value):
        raise ComposeError(f"{name}: expected one safe name")
    # Braces become entities: the page shows them as typed, and the project check does not see an unfilled slot.
    return html_module.escape(value, quote=True).replace("{", "&#123;").replace("}", "&#125;")


def container_bounds(document: str, selector: str) -> tuple[int, int]:
    if selector.startswith("#"):
        value = re.escape(selector[1:])
        marker = rf'\bid\s*=\s*(?:"{value}"|\'{value}\')'
    elif selector.startswith("."):
        value = re.escape(selector[1:])
        marker = rf'\bclass\s*=\s*(?:"[^"]*\b{value}\b[^"]*"|\'[^\']*\b{value}\b[^\']*\')'
    else:
        raise ComposeError(f"unsupported fragmentTarget: {selector}")
    opening = re.search(rf'<(?P<tag>[a-zA-Z][\w:-]*)\b(?=[^>]*{marker})[^>]*>', document)
    if not opening:
        raise ComposeError(f"container {selector} not found in project")
    tag = opening.group("tag")
    depth = 1
    for match in re.finditer(rf'</?{re.escape(tag)}\b[^>]*>', document[opening.end():], flags=re.I):
        token = match.group(0)
        if token.startswith("</"):
            depth -= 1
            if depth == 0:
                close_start = opening.end() + match.start()
                return opening.end(), close_start
        elif not token.rstrip().endswith("/>"):
            depth += 1
    raise ComposeError(f"container {selector} is not closed")


def ensure_dependencies(document: str, project: Path, dependencies: list[str], copy_files: bool = True) -> str:
    for dependency in dependencies:
        source = ROOT / dependency
        # The path inside the format is kept, so assets/slides/vendor/x.js goes to vendor/x.js.
        relative = Path(*Path(dependency).parts[2:]).as_posix()
        target = project / relative
        if copy_files and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        escaped = re.escape(relative)
        if target.suffix == ".js" and not re.search(rf'<script\b[^>]*src=["\'](?:\./)?{escaped}["\']', document):
            # Dependencies run before deck.js. Highlighting then happens once on the
            # source slides, before deck.js copies each slide for its reveal steps.
            tag = f'<script src="{relative}"></script>\n'
            runtime = re.search(r'<script\b[^>]*src=["\'](?:\./)?deck\.js(?:\?[^"\']*)?["\'][^>]*>', document)
            if runtime:
                document = document[:runtime.start()] + tag + document[runtime.start():]
            else:
                document = document.replace("</body>", tag + "</body>")
        if target.suffix == ".css" and not re.search(rf'<link\b[^>]*href=["\'](?:\./)?{escaped}["\']', document):
            document = document.replace("</head>", f'<link rel="stylesheet" href="{relative}">\n</head>')
    return document


def component_dependencies(surface: dict, markup: str) -> list[str]:
    """Scripts of registered components whose root class the markup uses, such as range.js for input.range."""
    used = {name for value in re.findall(r'\bclass\s*=\s*["\']([^"\']*)["\']', markup) for name in value.split()}
    found: list[str] = []
    for item in [*surface.get("foundations", []), *surface.get("components", [])]:
        if item.get("rootClass") in used:
            found.extend(item["dependencies"])
    return found


def atomic_write(path: Path, content: str) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        handle.write(content)
        temporary = Path(handle.name)
    temporary.replace(path)


SLIDE_KEY = re.compile(r"[a-z0-9][a-z0-9-]*")
# deck.js reads #12 as page twelve, so a key of digits only opens the wrong slide.
NUMERIC_KEY = re.compile(r"\d+")


def apply_slide_key(document: str, rendered: str, key: str | None) -> str:
    """Gives the source slide a stable key. The page number changes, the key does not."""
    if not key:
        raise ComposeError("the slide needs a stable key: --key slide-name")
    if not SLIDE_KEY.fullmatch(key):
        raise ComposeError("--key: lowercase Latin letters, digits and hyphens, for example pricing-risks")
    if NUMERIC_KEY.fullmatch(key):
        raise ComposeError(f"--key {key}: deck.js reads #{key} as a page number. Add a letter, for example q{key} or step-{key}")
    if re.search(rf'\bdata-key\s*=\s*["\']{re.escape(key)}["\']', document):
        raise ComposeError(f"slide key already taken: {key}")
    result, count = re.subn(r'<section class="slide\b([^>]*)>', lambda match: f'<section class="slide{match.group(1)} data-key="{key}">', rendered, count=1)
    if count != 1:
        raise ComposeError("source slide not found in the fragment")
    return result


def catalog_examples(surface: dict, layout: str) -> list[str]:
    return [item["id"] for item in surface.get("catalogExamples", []) if item.get("layout") == layout]


def catalog_source(surface: dict, layout: str) -> str:
    """Where the markup of a layout without a fragment comes from."""
    examples = " or ".join(f'data-catalog-example="{item}"' for item in catalog_examples(surface, layout))
    return (
        f"{layout} has layout guidance but no fragment. Copy the markup of {examples} from {CATALOG_PAGE}, "
        f'drop the data-catalog-example attribute, keep data-slide-layout="{layout}" and add a data-key'
    )


def missing_fragment(surface_id: str, surface: dict, fragment_id: str) -> str:
    if fragment_id in surface.get("layoutGuidance", {}):
        return catalog_source(surface, fragment_id) + f". Guidance: --fragment {fragment_id} --list-placeholders"
    available = ", ".join(item["id"] for item in surface["fragments"])
    return f"unknown fragment {fragment_id} for {surface_id}. Available: {available}"


def print_contract(surface: dict, fragment_id: str) -> None:
    fragment = next((item for item in surface["fragments"] if item["id"] == fragment_id), None)
    guidance = surface.get("layoutGuidance", {}).get(fragment_id)
    if fragment:
        print(f"{fragment['id']}: {fragment['purpose']}")
    else:
        print(f"{fragment_id}: {guidance['job']}")
        print(catalog_source(surface, fragment_id))
    if guidance:
        print(f"Job: {guidance['job']}")
        print("Use when:")
        for item in guidance["useWhen"]:
            print(f"  + {item}")
        print("Avoid when:")
        for item in guidance["avoidWhen"]:
            print(f"  - {item}")
        print("Fixed:")
        for item in guidance["fixed"]:
            print(f"  ! {item}")
        print("Variable:")
        for item in guidance["variable"]:
            print(f"  · {item}")
        print("Before building, write down the point, the data relation, the first frame, the reveal steps and the reason for the accent.")
        print("Layout rules: references/slides/selection.md")
        print(f"Template reveal: {guidance['reveal']['default']}")
        print(f"  {guidance['reveal']['guidance']}")
    if fragment:
        if guidance:
            print("Placeholders:")
        for name, kind in fragment["placeholders"].items():
            note = guidance.get("slots", {}).get(name) if guidance else None
            suffix = f". {note}" if note else ""
            shown = " | ".join(kind) if isinstance(kind, list) else kind
            print(f"  {name}: {shown}{suffix}")
    else:
        print("Slots, filled by hand in the copied markup:")
        for name, note in guidance["slots"].items():
            print(f"  {name}: {note}")
        print("Required traits: " + ", ".join(guidance["signature"]))
    if guidance and guidance["alternatives"]:
        print("Alternatives:")
        for item, reason in guidance["alternatives"].items():
            print(f"  {item}: {reason}")


def compose(index: Path, fragment_id: str, text_values: dict[str, str], html_values: dict[str, str], html_files: dict[str, str], dry_run: bool, key: str | None = None) -> str:
    document = index.read_text(encoding="utf-8")
    surface_id = detect_surface(document)
    surface = MANIFEST["surfaces"][surface_id]
    fragments = {fragment["id"]: fragment for fragment in surface["fragments"]}
    if fragment_id not in fragments:
        raise ComposeError(missing_fragment(surface_id, surface, fragment_id))
    fragment = fragments[fragment_id]
    embedded = index.name == "content.html" and surface_id == "interface"
    if embedded and fragment_id in PAGE_HEADERS:
        raise ComposeError("the host supplies the header, use --title at scaffold time for a local h1")
    kinds: dict[str, str | list[str]] = fragment["placeholders"]

    supplied: dict[str, tuple[str, str]] = {}
    for name, value in text_values.items():
        supplied[name] = ("set", value)
    for name, value in html_values.items():
        if name in supplied:
            raise ComposeError(f"{name}: value passed in more than one way")
        supplied[name] = ("html", value)
    for name, filename in html_files.items():
        if name in supplied:
            raise ComposeError(f"{name}: value passed in more than one way")
        source = Path(filename).expanduser()
        if not source.is_file():
            raise ComposeError(f"{name}: HTML file not found {source}")
        supplied[name] = ("html", source.read_text(encoding="utf-8"))

    unknown = set(supplied) - set(kinds)
    missing = {name for name, kind in kinds.items() if kind != "note"} - set(supplied)
    if unknown:
        raise ComposeError(f"unknown placeholders: {', '.join(sorted(unknown))}")
    if missing:
        raise ComposeError(f"placeholders not set: {', '.join(sorted(missing))}")

    template = (ROOT / fragment["path"]).read_text(encoding="utf-8")
    ids: list[str] = []
    values: dict[str, str] = {}
    for name, kind in kinds.items():
        mode, value = supplied.get(name, ("set", ""))
        if kind == "html" and mode != "html":
            raise ComposeError(f"{name}: pass HTML with --html or --html-file")
        if kind != "html" and mode != "set":
            raise ComposeError(f"{name}: pass type {kind} with --set")
        if kind == "note" and not value.strip():
            # An optional note left out takes its element with it, so no empty line is left on the slide.
            template = re.sub(rf"<(\w+)[^>]*>\{{\{{{name}\}}\}}</\1>", "", template)
            continue
        values[name] = validate_value(name, kind, value)
        if kind == "id":
            ids.append(value)
    rendered = fill_placeholders(template, values)
    for value in ids:
        if re.search(rf'\bid\s*=\s*["\']{re.escape(value)}["\']', document):
            raise ComposeError(f"id already exists in project: {value}")

    if surface_id == "slides":
        rendered = apply_slide_key(document, rendered, key)
    elif key:
        raise ComposeError("--key works only with slides")

    if embedded:
        close = Content(document).close_offset
    else:
        dependencies = dict.fromkeys([*fragment["dependencies"], *component_dependencies(surface, rendered)])
        document = ensure_dependencies(document, index.parent, list(dependencies), copy_files=not dry_run)
        _, close = container_bounds(document, surface["fragmentTarget"])
    separator = "" if document[:close].endswith("\n") else "\n"
    result = document[:close] + separator + rendered.rstrip() + "\n" + document[close:]
    if embedded:
        Content(result)
    if not dry_run:
        atomic_write(index, result)
    return rendered


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="Project folder, index.html or content.html")
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--fragment", help="Fragment id")
    selection.add_argument("--list-dependencies", action="store_true", help="Shared scripts the host should load once")
    selection.add_argument("--list-fragments", action="store_true", help="List the fragments available for the format")
    parser.add_argument("--set", dest="sets", action="append", default=[], metavar="NAME=VALUE", help="Text, id, number or name")
    parser.add_argument("--html", action="append", default=[], metavar="NAME=MARKUP", help="Explicitly trusted HTML markup")
    parser.add_argument("--html-file", action="append", default=[], metavar="NAME=PATH", help="Markup from a local file")
    parser.add_argument("--key", help="Stable slide key for the #key address, the deck map and edit reports")
    parser.add_argument("--list-placeholders", action="store_true", help="Show the contract of the chosen fragment")
    parser.add_argument("--dry-run", action="store_true", help="Check and print the fragment without changing the project")
    args = parser.parse_args()
    if args.list_placeholders and not args.fragment:
        parser.error("--list-placeholders needs --fragment")

    try:
        index = project_index(args.project)
        document = index.read_text(encoding="utf-8")
        surface = MANIFEST["surfaces"][detect_surface(document)]
        if args.list_dependencies:
            if index.name != "content.html":
                raise ComposeError("--list-dependencies needs embedded content")
            Content(document)
            for path in dict.fromkeys(component_dependencies(surface, document)):
                print(path)
            return
        if args.list_fragments:
            for item in surface["fragments"]:
                if index.name == "content.html" and item["id"] in PAGE_HEADERS:
                    continue
                print(f"{item['id']}: {item['purpose']}")
            return
        if args.list_placeholders:
            known = {item["id"] for item in surface["fragments"]} | set(surface.get("layoutGuidance", {}))
            if args.fragment not in known:
                raise ComposeError(missing_fragment(detect_surface(document), surface, args.fragment))
            print_contract(surface, args.fragment)
            return
        rendered = compose(
            index,
            args.fragment,
            parse_assignments(args.sets, "--set"),
            parse_assignments(args.html, "--html"),
            parse_assignments(args.html_file, "--html-file"),
            args.dry_run,
            args.key,
        )
    except (ValueError, OSError) as error:
        parser.error(str(error))
    if args.dry_run:
        print(rendered, end="" if rendered.endswith("\n") else "\n")
    else:
        print(f"✓ added fragment {args.fragment}: {index}")


if __name__ == "__main__":
    main()
