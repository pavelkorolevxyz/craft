#!/usr/bin/env python3
"""Builds the GitHub Pages site with the home page, the catalogs and the shared assets."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
from pathlib import Path

from build import replace_output

ROOT = Path(__file__).resolve().parent.parent
IMAGES = ("interface-catalog-dark.png", "slides-catalog-grid.png", "interface-showcase-dark.png",
          "slides-case-study-cover.png", "slides-delivery-demo-cover.png")
# Sample cards show the shots at about 300 px, so 720 px covers a 2x screen.
PREVIEW_WIDTH = 720
# pages.py writes this file into the site, so the next run knows it may replace the folder.
PAGES_MARKER = ".craft-pages"
# What an older pages.py wrote without the marker: folders and files.
PAGES_FOLDERS = {"assets", "catalog", "images"}
PAGES_FILES = {"index.html", ".nojekyll"}


def preview(source: Path, target: Path) -> None:
    """Writes a WebP preview of a baseline screenshot with ImageMagick."""
    tool = shutil.which("magick") or shutil.which("convert")
    if not tool:
        raise SystemExit("pages.py needs ImageMagick (magick or convert) to build the previews")
    subprocess.run([tool, str(source), "-resize", f"{PREVIEW_WIDTH}x", "-quality", "80", str(target)], check=True)


def is_legacy_site(target: Path, names: set[str]) -> bool:
    """True when target holds only what an older pages.py wrote, with its home page and .nojekyll."""
    return (
        PAGES_FILES <= names <= PAGES_FOLDERS | PAGES_FILES
        and all((target / name).is_file() for name in names & PAGES_FILES)
        and all((target / name).is_dir() for name in names & PAGES_FOLDERS)
    )


def build(target: Path, repository: str) -> None:
    replace_output(target, PAGES_MARKER, is_legacy_site)
    for name in ("assets", "catalog"):
        shutil.copytree(ROOT / name, target / name)
    (target / "images").mkdir()
    for name in IMAGES:
        preview(ROOT / "tests/visual/baseline" / name, target / "images" / Path(name).with_suffix(".webp").name)

    # The home page lives in site/ and links to ../assets and ../catalog, so it
    # works when opened from the repo. On the site it sits at the root.
    home = (ROOT / "site/index.html").read_text(encoding="utf-8")
    home = home.replace('"../assets/', '"assets/').replace('"../catalog/', '"catalog/')
    # The source page shows the baseline screenshots, so it works when opened from the repo.
    # On the site they are the WebP previews built above.
    home = re.sub(r'"\.\./tests/visual/baseline/([\w-]+)\.png"', r'"images/\1.webp"', home)
    home = home.replace("https://github.com/OWNER/REPO", repository).replace("OWNER/REPO", repository.removeprefix("https://github.com/"))
    if '"../' in home:
        line = home[:home.index('"../')].count("\n") + 1
        raise SystemExit(f"site/index.html line {line} links outside the site: add a rewrite to pages.py")
    (target / "index.html").write_text(home, encoding="utf-8")

    # References and the README stay off the site. Links to them point to the repository.
    for page in (target / "catalog").rglob("*.html"):
        html = page.read_text(encoding="utf-8")
        linked = re.sub(r'href="(?:\.\./)+((?:README|SKILL)\.md|references/[^"]+\.md)"',
                        lambda match: f'href="{repository}/blob/main/{match.group(1)}"', html)
        if linked != html:
            page.write_text(linked, encoding="utf-8")
    (target / ".nojekyll").write_text("", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "artifacts/pages")
    parser.add_argument("--repository", default=os.environ.get("GITHUB_REPOSITORY"),
                        help="GitHub repository as owner/name. In Actions it comes from GITHUB_REPOSITORY")
    args = parser.parse_args()
    if not args.repository:
        parser.error("pass --repository owner/name")
    build(args.out.expanduser().resolve(), f"https://github.com/{args.repository}")
    print(f"Done: site built in {args.out}")


if __name__ == "__main__":
    main()
