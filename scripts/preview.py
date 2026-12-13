#!/usr/bin/env python3
"""Build a disposable standalone host for an embedded Craft interface."""

from __future__ import annotations

import argparse
import shutil
import tempfile
from pathlib import Path

from compose import component_dependencies, ensure_dependencies
from embedded import Content, project_file
from lib import MANIFEST
from scaffold import LANGUAGE_TAG, scaffold_interface


def build_preview(source: Path, target: Path, width: int | None = None) -> Path:
    if source.name != "content.html" or not source.is_file():
        raise ValueError("expected an embedded project with content.html")
    if target == source.parent or source.parent in target.parents:
        raise ValueError("keep the preview outside the source folder")
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ValueError(f"preview destination must be empty: {target}")
    if width is not None and width < 1:
        raise ValueError("width must be positive")
    markup = source.read_text(encoding="utf-8")
    content = Content(markup)
    if not LANGUAGE_TAG.fullmatch(content.lang):
        raise ValueError("invalid content language")
    target.mkdir(parents=True, exist_ok=True)
    scaffold_interface(target, content.name, content.lang, "local", "blank")
    index = target / "index.html"
    host = index.read_text(encoding="utf-8")
    if content.has_title:
        host = host.replace(f"<h1>{content.name}</h1>", "")
    assets = source.parent / "assets"
    if assets.is_dir():
        shutil.copytree(assets, target / "assets")
    scripts = component_dependencies(MANIFEST["surfaces"]["interface"], markup)
    host = ensure_dependencies(host, target, list(dict.fromkeys(scripts)))
    for name, anchor, tag in (
        ("content.css", "</head>", '<link rel="stylesheet" href="content.css">'),
        ("content.js", "</body>", '<script src="content.js"></script>'),
    ):
        local = source.parent / name
        if local.is_file():
            shutil.copy2(local, target / name)
            host = host.replace(anchor, tag + "\n" + anchor)
    size = f' style="max-width:{width}px"' if width else ""
    host = host.replace('<div id="craft-content"></div>', f'<div{size}>\n{markup}</div>')
    index.write_text(host, encoding="utf-8")
    return index


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="Embedded folder or content.html")
    parser.add_argument("--output", type=Path, help="New or empty folder outside the project")
    parser.add_argument("--width", type=int, help="Limit the host slot width in CSS pixels")
    args = parser.parse_args()
    target = args.output or Path(tempfile.mkdtemp(prefix="craft-preview-"))
    try:
        index = build_preview(project_file(args.project), target.expanduser().resolve(), args.width)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(index.as_uri())


if __name__ == "__main__":
    main()
