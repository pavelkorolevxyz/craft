#!/usr/bin/env python3
"""Reports how the classes of the public Craft CSS API are used."""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from lib import ASSETS, MANIFEST, ROOT

CLASS = re.compile(r"\.(-?[_a-zA-Z]+[\w-]*)")
COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
# A class name is a whole run of word characters and hyphens in the text.
TOKEN = re.compile(r"[\w-]+")


def class_definitions(paths: list[Path]) -> dict[str, list[str]]:
    definitions: dict[str, list[str]] = defaultdict(list)
    for path in paths:
        # A class named in a comment, such as `[data-reveal] .something`, is not defined.
        text = COMMENT.sub("", path.read_text(encoding="utf-8"))
        for match in re.finditer(r"([^{}]+)\{", text):
            selector = match.group(1)
            for name in CLASS.findall(selector):
                relative = path.relative_to(ROOT).as_posix()
                if relative not in definitions[name]:
                    definitions[name].append(relative)
    return dict(definitions)


def read_all(paths: list[Path]) -> set[str]:
    """Every token of the files. A name is used when it stands alone, not inside a longer name."""
    return {token for path in paths if path.is_file() for token in TOKEN.findall(path.read_text(encoding="utf-8", errors="ignore"))}


# In the docs a word in the prose is not a class. A plain word such as
# "cluster" or "handle" counts only where it is written as a class: .name in a
# selector or a token of class="...". A bare `name` in backticks does not
# count, since `table` or `cover` is often a tag or a value. The dot must not
# follow a word character or a slash, so index.html, deck.js and unpkg.com
# name no class.
DOTTED = re.compile(r"(?<![\w/])\.(-?[_a-zA-Z][\w-]*)(?![\w-])")
CLASS_ATTRIBUTE = re.compile(r"""\bclass=(?:"([^"]*)"|'([^']*)')""")


def read_classes(paths: list[Path]) -> set[str]:
    """Names the docs write as classes."""
    names: set[str] = set()
    for path in paths:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        names.update(DOTTED.findall(text))
        for double, single in CLASS_ATTRIBUTE.findall(text):
            names.update((double or single).split())
    return names


def audit() -> dict[str, object]:
    css_paths = [
        ASSETS / "shared/tokens.css",
        ASSETS / "interfaces/theme.css",
        ASSETS / "slides/base.css",
        ASSETS / "slides/theme.css",
    ]
    public_html: list[Path] = []
    for surface in MANIFEST["surfaces"].values():
        public_html.extend(ROOT / path for path in surface["entrypoints"])
        public_html.extend(ROOT / fragment["path"] for fragment in surface["fragments"])
    public_js = list(ASSETS.rglob("*.js"))
    references = sorted((ROOT / "references").rglob("*.md")) + [ROOT / "README.md", ROOT / "SKILL.md"]
    catalogs = sorted((ROOT / "catalog").rglob("*.html"))

    definitions = class_definitions(css_paths)
    public_text = read_all([*public_html, *public_js])
    reference_text = read_classes(references)
    catalog_text = read_all(catalogs)
    dynamic = set(MANIFEST.get("dynamicCssClasses", []))
    catalog_classes = {name for surface in MANIFEST["surfaces"].values() for name in surface.get("catalogCssClasses", [])}
    unknown_dynamic = (dynamic | catalog_classes) - set(definitions)
    assert not unknown_dynamic, f"registered classes are not defined: {', '.join(sorted(unknown_dynamic))}"
    missing_catalog_classes = {name for name in catalog_classes if name not in catalog_text}
    assert not missing_catalog_classes, f"catalog does not show classes: {', '.join(sorted(missing_catalog_classes))}"
    groups: dict[str, list[str]] = {"runtime": [], "documented": [], "catalogOnly": [], "unused": []}
    for name in sorted(definitions):
        if name in dynamic or name in catalog_classes or name in public_text:
            groups["runtime"].append(name)
        elif name in reference_text:
            groups["documented"].append(name)
        elif name in catalog_text:
            groups["catalogOnly"].append(name)
        else:
            groups["unused"].append(name)
    return {
        "summary": {key: len(value) for key, value in groups.items()} | {"defined": len(definitions)},
        "groups": groups,
        "definitions": definitions,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print the full machine-readable report")
    parser.add_argument("--fail-on-unused", action="store_true", help="Exit with an error on unused classes")
    args = parser.parse_args()
    report = audit()
    groups: dict[str, list[str]] = report["groups"]  # type: ignore[assignment]
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        summary: dict[str, int] = report["summary"]  # type: ignore[assignment]
        print(
            "CSS API: "
            f"defined {summary['defined']}, in public mechanics {summary['runtime']}, "
            f"docs only {summary['documented']}, catalog only {summary['catalogOnly']}, "
            f"unused {summary['unused']}"
        )
        for key, title in (("documented", "Docs only"), ("catalogOnly", "Catalog only"), ("unused", "Unused")):
            values = groups[key]
            if values:
                print(f"{title}: {', '.join(values)}")
    if args.fail_on_unused and (groups["catalogOnly"] or groups["unused"]):
        raise SystemExit("Found classes outside the public mechanics")


if __name__ == "__main__":
    main()
