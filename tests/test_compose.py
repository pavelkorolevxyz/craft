#!/usr/bin/env python3
"""Checks safe composition of interface and slide fragments."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from lib import ROOT, node, scaffold, run

COMPOSE = ROOT / "scripts/compose.py"
CHECK_PROJECT = ROOT / "scripts/check_project.py"



def slot(name: str) -> str:
    """A placeholder written as a value. Built here so the source check does not read it as a template slot."""
    return "{" * 2 + name + "}" * 2

def command(project: Path, *args: str, success: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run([sys.executable, str(COMPOSE), str(project), *args], cwd=ROOT, text=True, capture_output=True)
    if success:
        assert result.returncode == 0, result.stderr
    else:
        assert result.returncode != 0, "the command should have failed"
    return result


def test_interface(root: Path) -> None:
    project = root / "interface"
    scaffold(project, "interface", "blank", "Composition check")
    index = project / "index.html"

    before = index.read_text(encoding="utf-8")
    available = command(project, "--list-fragments")
    assert "split-workspace:" in available.stdout and "flow:" not in available.stdout
    assert index.read_text(encoding="utf-8") == before
    preview = command(
        project,
        "--fragment", "section",
        "--set", "SECTION_ID=alpha",
        "--set", "SECTION_TITLE=<Heading>",
        "--html", "SECTION_CONTENT=<p>Contents</p>",
        "--dry-run",
    )
    assert "&lt;Heading&gt;" in preview.stdout and index.read_text(encoding="utf-8") == before

    command(
        project,
        "--fragment", "section",
        "--set", "SECTION_ID=alpha",
        "--set", "SECTION_TITLE=<Heading>",
        "--set", "SECTION_SUMMARY=",
        "--html", "SECTION_CONTENT=<p>Contents</p>",
    )
    html = index.read_text(encoding="utf-8")
    assert 'id="alpha"' in html and "&lt;Heading&gt;" in html and "<p>Contents</p>" in html
    assert "<p></p>" not in html and "<p></p>" not in preview.stdout
    assert "{{" not in html

    command(
        project,
        "--fragment", "section",
        "--set", "SECTION_ID=alpha",
        "--set", "SECTION_TITLE=Repeat",
        "--set", "SECTION_SUMMARY=",
        "--html", "SECTION_CONTENT=",
        success=False,
    )
    command(
        project,
        "--fragment", "section",
        "--set", "SECTION_ID=beta",
        "--set", "SECTION_TITLE=Wrong mode",
        "--set", "SECTION_SUMMARY=",
        "--set", "SECTION_CONTENT=<p>Not allowed</p>",
        success=False,
    )

    (project / "section-nav.js").unlink()
    before_dry_run = {path.name: path.read_bytes() for path in project.iterdir() if path.is_file()}
    command(
        project,
        "--fragment", "section-nav",
        "--set", "NAV_LABEL=Sections",
        "--html", 'NAV_LINKS=<a href="#alpha">First</a>',
        "--dry-run",
    )
    after_dry_run = {path.name: path.read_bytes() for path in project.iterdir() if path.is_file()}
    assert after_dry_run == before_dry_run, "--dry-run changed project files"

    command(
        project,
        "--fragment", "section-nav",
        "--set", "NAV_LABEL=Sections",
        "--html", 'NAV_LINKS=<a href="#alpha">First</a>',
    )
    html = index.read_text(encoding="utf-8")
    assert (project / "section-nav.js").is_file()
    assert html.count('<script src="section-nav.js"></script>') == 1

    command(
        project,
        "--fragment", "tabs",
        "--set", "TABS_LABEL=Modes",
        "--html", 'TAB_BUTTONS=<button type="button" role="tab" id="tab-a" aria-controls="panel-a">First</button>',
        "--html", 'TAB_PANELS=<div role="tabpanel" id="panel-a" aria-labelledby="tab-a">Contents</div>',
    )
    html = index.read_text(encoding="utf-8")
    assert (project / "tabs.js").is_file()
    assert html.count('<script src="tabs.js"></script>') == 1

    # A slider passed as markup brings range.js, which paints the passed part of the track.
    slider = '<input class="range" id="window" type="range" min="1" max="60" value="15" aria-label="Window">'
    for name in ("gamma", "delta"):
        command(project, "--fragment", "section", "--set", f"SECTION_ID={name}", "--set", "SECTION_TITLE=Window",
                "--set", "SECTION_SUMMARY=", "--html", f"SECTION_CONTENT={slider.replace('window', name)}")
    html = index.read_text(encoding="utf-8")
    assert (project / "range.js").is_file() and html.count('<script src="range.js"></script>') == 1, "a .range came without range.js"
    run(sys.executable, CHECK_PROJECT, project)


def test_embedded(root: Path) -> None:
    project = root / "forecast"
    generator = ROOT / "scripts/scaffold.py"
    run(sys.executable, generator, project, "--shell", "embedded", "--template", "document")
    source = project / "content.html"
    assert {p.name for p in project.iterdir()} == {"content.html", "assets"}
    assert source.read_text() == '<article data-craft-content="forecast" class="reading">\n</article>\n'
    args = ("--fragment", "section", "--set", "SECTION_ID=forecast-week", "--set", "SECTION_TITLE=Week")
    before = source.read_bytes()
    command(project, *args, "--html", "SECTION_CONTENT=<p>Preview</p>", "--dry-run")
    for invalid in ('<button data-theme-toggle>Theme</button>', '<script src="theme.js"></script>',
                    '<main>Nested</main>', '<div id="forecast-week-title"></div>'):
        command(project, *args, "--html", f"SECTION_CONTENT={invalid}", success=False)
    assert source.read_bytes() == before
    command(source, *args, "--html", 'SECTION_CONTENT=<div class="prose"><p>Daily data</p></div>')
    command(project, "--fragment", "section-nav", "--set", "NAV_LABEL=Sections",
            "--html", 'NAV_LINKS=<a href="#forecast-week">Week</a>')
    for name in ("first", "second"):
        command(project, "--fragment", "code-block", "--set", f"CODE_ID=forecast-{name}",
                "--set", "CODE_LABEL=Example", "--set", "CODE=a < b")
    scripts = command(project, "--list-dependencies").stdout.splitlines()
    assert sorted(scripts) == ["assets/interfaces/" + name for name in ("code-highlight.js", "copy.js", "section-nav.js")]
    content = source.read_text()
    assert "<script" not in content and "<h1" not in content and "a &lt; b" in content
    assert {p.name for p in project.iterdir()} == {"content.html", "assets"}
    (project / "content.css").write_text('[data-craft-content="forecast"] p { text-wrap: pretty; }')
    (project / "content.js").write_text('document.querySelector(\'[data-craft-content="forecast"]\').dataset.ready = "yes";')
    (project / "assets/source.txt").write_text("Local data")
    output = root / "preview"
    run(sys.executable, ROOT / "scripts/preview.py", project, "--output", output, "--width", "360")
    preview = (output / "index.html").read_text()
    assert content in preview and "max-width:360px" in preview and preview.count("<h1>") == 1
    for name in ("content.css", "content.js", "section-nav.js", "code-highlight.js", "copy.js"):
        assert (output / name).is_file() and preview.count(f'"{name}"') == 1
    assert (output / "assets/source.txt").read_text() == "Local data"
    run(sys.executable, CHECK_PROJECT, project, "--full")
    assert source.read_text() == content and not (project / "index.html").exists()

    block = root / "other"
    run(sys.executable, generator, block, "--shell", "embedded", "--name", "sample",
        "--title", "A & B", "--lang", "en-GB")
    assert '<div data-craft-content="sample" lang="en-GB">\n  <h1>A &amp; B</h1>' in (block / "content.html").read_text()
    run(sys.executable, CHECK_PROJECT, block / "content.html", "--static-only")
    for flags in (("--surface", "slides"), ("--template", "bare"), ("--delivery", "web"), ("--name", "a b")):
        invalid = root / "invalid"
        result = subprocess.run([sys.executable, generator, invalid, "--shell", "embedded", *flags], capture_output=True)
        assert result.returncode != 0 and not invalid.exists()
    print("✓ embedded output, host dependencies and isolated preview")


def test_slides(root: Path) -> None:
    project = root / "slides"
    scaffold(project, "slides", "deck", "Composition check")
    available = command(project, "--list-fragments")
    assert len(available.stdout.splitlines()) == 15
    assert "comparison:" in available.stdout and "quote:" not in available.stdout
    unknown = command(project, "--fragment", "nonexistent", "--list-placeholders", success=False)
    assert "Available:" in unknown.stderr and "comparison" in unknown.stderr
    # A layout with guidance but no fragment prints its guidance and the catalog example to copy.
    quote = command(project, "--fragment", "metrics", "--list-placeholders")
    assert "no fragment" in quote.stdout and 'data-catalog-example="metrics"' in quote.stdout, quote.stdout
    assert "catalog/slides/index.html" in quote.stdout and "Job:" in quote.stdout and ".scoreboard" in quote.stdout
    context = command(project, "--fragment", "context", "--list-placeholders")
    assert 'data-catalog-example="speaker-context"' in context.stdout, context.stdout
    build = command(project, "--fragment", "metrics", "--key", "numbers", success=False)
    assert "no fragment" in build.stderr and 'data-catalog-example="metrics"' in build.stderr, build.stderr
    command(project, "--list-fragments", "--list-placeholders", success=False)
    listing = command(project, "--fragment", "list", "--list-placeholders")
    assert "Job:" in listing.stdout and "Avoid when:" in listing.stdout
    assert "SLIDE_TITLE: text" in listing.stdout and "LIST_ITEMS: html" in listing.stdout
    assert "Fixed:" in listing.stdout and "all points are of one kind" in listing.stdout
    assert "references/slides/selection.md" in listing.stdout
    comparison = command(project, "--fragment", "comparison", "--list-placeholders")
    assert "shared criterion" in comparison.stdout and "two independent topics" in comparison.stdout
    flow = command(project, "--fragment", "flow", "--list-placeholders")
    assert "a central position does not earn an accent" in flow.stdout
    assert "the incoming link with the next node" in flow.stdout
    items = ("--fragment", "list", "--set", "SLIDE_TITLE=Structure", "--set", "LIST_STYLE=bullets",
             "--html", 'LIST_ITEMS=<li data-n="01">First</li><li data-n="02">Second</li>')
    missing = command(project, *items, success=False)
    assert "--key" in missing.stderr, "slide without a stable key was accepted"
    invalid = command(project, *items, "--key", "Structure", success=False)
    assert "lowercase Latin" in invalid.stderr
    # deck.js reads #12 as a page number, so a key of digits only would open the wrong slide.
    numeric = command(project, *items, "--key", "12", success=False)
    assert "page number" in numeric.stderr, numeric.stderr
    # Values are filled in one pass: a slot name inside a value stays text.
    nested = command(project, "--fragment", "list", "--set", "SLIDE_TITLE=See " + slot("LIST_ITEMS"), "--set", "LIST_STYLE=bullets",
                     "--html", 'LIST_ITEMS=<li data-n="01">Raw</li>', "--key", "nested", "--dry-run")
    assert nested.stdout.count("<li") == 1 and "See &#123;&#123;LIST_ITEMS&#125;&#125;" in nested.stdout, nested.stdout
    command(project, *items, "--key", "structure")
    duplicate = command(project, *items, "--key", "structure", success=False)
    assert "already taken" in duplicate.stderr
    index = project / "index.html"
    html = index.read_text(encoding="utf-8")
    assert html.count('<section class="slide') == 2 and 'data-slide-layout="list"' in html
    assert 'data-slide-layout="list" data-key="structure"' in html, "key not written to the source slide"

    # The first item may appear with the heading. The rest are revealed.
    mixed = html.replace('<li data-n="02">Second</li>', '<li class="frag" data-n="02">Second</li>')
    index.write_text(mixed, encoding="utf-8")
    run(sys.executable, CHECK_PROJECT, project)

    # The style is one of two classes. Anything else would render an unstyled list.
    style = command(project, "--fragment", "list", "--set", "SLIDE_TITLE=Points", "--set", "LIST_STYLE=numbered",
                    "--html", "LIST_ITEMS=<li>One</li>", "--key", "points", success=False)
    assert "expected one of bullets, plain-list" in style.stderr
    # Point titles from the slot example keep heading levels whole right after the cover,
    # and a nested plain list inside a numbered point needs no numbers of its own.
    command(project, "--fragment", "list", "--set", "SLIDE_TITLE=Points", "--set", "LIST_STYLE=bullets",
            "--html", 'LIST_ITEMS=<li data-n="01"><div><strong>Point</strong><small>Note</small>'
                      '<ul class="plain-list"><li>Detail</li></ul></div></li>', "--key", "points")
    run(sys.executable, CHECK_PROJECT, project)
    unnumbered = index.read_text(encoding="utf-8").replace('<li data-n="01"><div><strong>Point', '<li><div><strong>Point')
    index.write_text(unnumbered, encoding="utf-8")
    failed = subprocess.run([sys.executable, str(CHECK_PROJECT), str(project)], capture_output=True, text=True)
    assert failed.returncode != 0 and "without data-n" in failed.stdout + failed.stderr
    index.write_text(unnumbered.replace('<li><div><strong>Point', '<li data-n="01"><div><strong>Point'), encoding="utf-8")

    # A dependency from a nested format folder goes to the same subfolder, not the project root.
    values = ["--set", "SLIDE_TITLE=Code", "--set", "CODE_LANGUAGE=python", "--set", "HIGHLIGHT_LINES=1",
              "--set", "CODE=print(1)", "--set", "FINDING=Takeaway"]
    command(project, "--fragment", "code", *values, "--key", "code")
    assert not (project / "highlight.min.js").exists(), "highlighting was copied to the project root"
    page = index.read_text(encoding="utf-8")
    assert page.index("code-highlight.js") < page.index('src="deck.js'), "code scripts must run before deck.js copies the slides"
    assert index.read_text(encoding="utf-8").count("highlight.min.js") == 1

    # An optional note left out leaves no empty element. A statement has no note at all.
    figure = command(project, "--fragment", "figure", "--set", "SLIDE_TITLE=Result", "--html", "MEDIA=<p>Image</p>",
                     "--set", "FINDING=Look here", "--key", "result", "--dry-run")
    assert "type-note" not in figure.stdout and "{{" not in figure.stdout
    sourced = command(project, "--fragment", "figure", "--set", "SLIDE_TITLE=Result", "--html", "MEDIA=<p>Image</p>",
                      "--set", "FINDING=Look here", "--set", "SOURCE=Vendor report", "--key", "result", "--dry-run")
    assert '<p class="type-note">Vendor report</p>' in sourced.stdout
    claim = command(project, "--fragment", "statement", "--set", "STATEMENT=One point", "--key", "claim", "--dry-run")
    assert "type-note" not in claim.stdout
    extra = command(project, "--fragment", "statement", "--set", "STATEMENT=One point", "--set", "QUALIFIER=Detail",
                    "--key", "claim", success=False)
    assert "unknown placeholders" in extra.stderr
    empty_html = command(project, "--fragment", "figure", "--set", "SLIDE_TITLE=Result", "--html", "MEDIA=<p>Image</p>",
                         "--set", "FINDING=Look here", "--html", "SOURCE=", "--key", "result", "--dry-run", success=False)
    assert "with --set" in empty_html.stderr


def test_cover(root: Path) -> None:
    project = root / "cover"
    run(sys.executable, ROOT / "scripts/scaffold.py", project, "--surface", "slides", "--title", "Talk", "--author", "Pavel Korolev")
    html = (project / "index.html").read_text(encoding="utf-8")
    assert 'data-slide-layout="cover" data-key="cover"' in html and "s-title-card" not in html
    assert '<p class="byline">Pavel Korolev</p>' in html and '<h1 class="type-hero">Talk</h1>' in html
    run(sys.executable, CHECK_PROJECT, project)

    # A title that names another slot stays text: the h1 does not become the byline.
    slotted = root / "cover-slot"
    run(sys.executable, ROOT / "scripts/scaffold.py", slotted, "--surface", "slides", "--title", slot("BYLINE"), "--author", "Pavel Korolev")
    html = (slotted / "index.html").read_text(encoding="utf-8")
    assert '<h1 class="type-hero">&#123;&#123;BYLINE&#125;&#125;</h1>' in html and html.count("Pavel Korolev") == 1, html
    run(sys.executable, CHECK_PROJECT, slotted, "--static-only")


def test_deck_map_parity(root: Path) -> None:
    """deck_map.py and craftDeck.pages() give the same pages, also for a void .frag."""
    project = root / "map"
    scaffold(project, "slides", "deck", "Map check")
    index = project / "index.html"
    slides = (
        '<section class="slide" data-slide-layout="figure" data-key="shot"><div class="pad"><h2 class="slide-title">Shot</h2>'
        '<img class="frag" alt="" src="favicon.svg"><img class="frag" alt="" src="favicon.svg"/>'
        '<p class="frag" data-frag="with-previous">Note</p></div><p class="slide-number"></p></section>\n'
        '<section class="slide" data-slide-layout="statement" data-key="after"><div class="pad"><h2 class="slide-title">After</h2>'
        '<p class="frag">One</p></div><p class="slide-number"></p></section>\n'
    )
    head, tail = index.read_text(encoding="utf-8").rsplit("</section>", 1)
    index.write_text(head + "</section>\n" + slides + tail, encoding="utf-8")
    mapped = json.loads(run(sys.executable, ROOT / "scripts/deck_map.py", project, "--json").stdout)
    script = """
import { launch } from '%s';
const page = await launch();
// close() stops the browser and removes its profile folder, also on failure.
try {
  await page.navigate(process.argv[1], "document.readyState === 'complete' && Boolean(window.craftDeck)");
  console.log(JSON.stringify(await page.evaluate('craftDeck.pages()')));
} finally {
  await page.close();
}
""" % (ROOT / "scripts/cdp.mjs").as_uri()
    result = subprocess.run([node(), "--input-type=module", "-e", script, index.as_uri()], cwd=ROOT, text=True, capture_output=True, timeout=120)
    assert result.returncode == 0, result.stderr
    browser = json.loads(result.stdout)
    fields = ("page", "key", "step", "steps", "title")
    assert [[item[name] for name in fields] for item in mapped] == [[item[name] for name in fields] for item in browser], (
        f"deck_map.py and deck.js disagree:\n{mapped}\n{browser}"
    )
    assert [item["steps"] for item in mapped if item["key"] == "shot"] == [2, 2, 2], "a void .frag was not counted"


def test_audit_reads_classes(root: Path) -> None:
    """The CSS audit counts .name and class="..." in the docs, not file names, hosts or bare backticked words."""
    from audit_css import read_classes

    doc = root / "audit.md"
    doc.write_text(
        "Open `index.html`, load deck.js from unpkg.com or ./media.js. A `table` on the `cover`.\n"
        'Use `.bar-list` and <div class="tag tag--ok">, or .plain-list in a selector.\n',
        encoding="utf-8",
    )
    names = read_classes([doc])
    assert names == {"bar-list", "tag", "tag--ok", "plain-list"}, f"the audit read the wrong classes: {sorted(names)}"
    print("✓ the CSS audit ignores file names, hosts and bare words")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="craft-compose-") as directory:
        root = Path(directory)
        test_audit_reads_classes(root)
        test_interface(root)
        test_embedded(root)
        test_slides(root)
        test_cover(root)
        test_deck_map_parity(root)
    print("Done: safe fragment composition checked")


if __name__ == "__main__":
    main()
