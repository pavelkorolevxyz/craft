#!/usr/bin/env python3
"""Checks that the deck state pass catches past breakages.

Each fixture reproduces one class of bug from real work on a talk:
clipped text, a jumping reveal, an empty static frame, a hidden clip
that keeps playing, and so on. The good deck must pass. Each broken one
must fail with a clear message.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from lib import ROOT, BrowserSession, node, scaffold

PROBE = ROOT / "scripts/deck_probe.mjs"
CHECK_PROJECT = ROOT / "scripts/check_project.py"
MEDIA = ROOT / "tests/fixtures/media"
QR = subprocess.run(
    [sys.executable, str(ROOT / "scripts/qr.py"), "https://example.com/", "--link"],
    check=True, text=True, capture_output=True,
).stdout if shutil.which("qrencode") else None

LIST = """<section class="slide" data-slide-layout="list" data-key="points">
  <div class="pad"><h2 class="slide-title">Three points</h2>
    <ul class="bullets">
      <li data-n="01"><div><h3>The first point appears with the heading</h3></div></li>
      <li class="frag" data-n="02"><div><h3>Second point</h3></div></li>
      <li class="frag" data-n="03"><div><h3>Third point</h3></div></li>
    </ul>
    <p class="type-note frag" data-frag="with-previous">The caption appears with the third point</p></div>
  <p class="slide-number"></p>
</section>"""

METRIC = """<section class="slide" data-slide-layout="metrics" data-key="numbers">
  <div class="pad"><p class="slide-title">Number</p>
    <div class="scoreboard"><div class="frag"><div><div class="v type-metric" data-count>12,400</div><div class="k">views</div></div></div></div>
  </div>
  <p class="slide-number"></p>
</section>"""

FLOW = """<section class="slide s-flow" data-slide-layout="flow" data-key="path">
  <div class="pad"><p class="slide-title">Request path</p>
    <div class="flow place-fill">
      <div class="flow-node"><strong>Client</strong></div>
      <div class="flow-step frag"><b class="flow-arrow" aria-hidden="true"></b><div class="flow-node"><strong>Server</strong></div></div>
    </div></div>
  <p class="slide-number"></p>
</section>"""

VIDEO = """<section class="slide s-figure" data-slide-layout="figure" data-key="{key}">
  <div class="pad"><p class="slide-title">Recording</p>
    <div class="figure columns content-aside place-fill">
      <div class="frame"><video preload="none" class="media-contain" src="clip.webm" poster="clip-poster.png" {attrs}></video></div>
      <div class="content-block"><p class="frag type-note">Note on the recording</p></div>
    </div>
  </div>
  <p class="slide-number"></p>
</section>"""

END = """<section class="slide s-end" data-slide-layout="end" data-key="end">
  <div class="pad"><h2 class="type-hero">Thank you</h2>
  {qr}
  </div>
  <p class="slide-number"></p>
</section>"""

BENTO = """<section class="slide s-bento" data-slide-layout="bento" data-key="stack">
  <div class="pad"><p class="slide-title">Stack</p>
    <div class="bento">
      <ul class="bento-row"><li class="bento-tile" style="--span:4">Python</li><li class="bento-tile" style="--span:4">SQLite</li><li class="bento-tile" style="--span:4">Electron</li></ul>
      <ul class="bento-row"><li class="bento-tile" style="--span:6">React</li><li class="bento-tile is-accent" style="--span:6">FFmpeg</li></ul>
    </div></div>
  <p class="slide-number"></p>
</section>"""

DEMO = """<section class="slide s-shot" data-slide-layout="screenshot" data-key="demo-full">
  <figure class="shot"><video preload="none" class="media-cover" src="clip.webm" poster="clip-poster.png" aria-label="Recording" loop></video></figure>
  <p class="slide-title" data-exit="intended">Demo</p>
  <p class="slide-number"></p>
</section>"""

GOOD = "\n".join([
    BENTO, DEMO,
    LIST, METRIC, FLOW,
    VIDEO.format(key="demo", attrs='loop data-playback-rate="1.5"'),
    # A slow clip moves a quarter as far in the same time and still plays.
    VIDEO.format(key="slow", attrs='loop data-playback-rate="0.25"'),
    VIDEO.format(key="scene-a", attrs='loop data-media="scene" data-scene="bg"'),
    VIDEO.format(key="scene-b", attrs='loop data-media="scene" data-scene="bg"'),
    END.format(qr=QR or ""),
])

STATEMENT = """<section class="slide s-statement" data-slide-layout="statement" data-key="{key}">
  <div class="pad">{body}</div>
  <p class="slide-number"></p>
</section>"""

# Name, slides, local CSS, local JS, expected message substring.
CASES: list[tuple[str, str, str, str, str | None]] = [
    ("good deck", GOOD, "", "", None),
    ("text clipped by container",
     STATEMENT.format(key="clip", body='<div style="height:4cqh;overflow:hidden"><h2 class="type-hero">A long statement that does not fit the given height</h2></div>'),
     "", "", "text clipped by container"),
    ("reveal shifts shown content", LIST, ".frag:not([data-shown]) { display: none; }", "", "reveal shifts content already shown"),
    ("animation with a final frame reaches the end in static mode",
     STATEMENT.format(key="late", body='<h2 class="type-hero late">Statement</h2>'),
     ".late { opacity: 0; } .late { animation: late-in .3s 1s forwards; } @keyframes late-in { to { opacity: 1; } }",
     "", None),
    ("content appears only with motion",
     STATEMENT.format(key="late", body='<h2 class="type-hero late">Statement</h2>'),
     '.late { opacity: 0; } :root[data-motion-state="on"] .late { animation: late-in .3s forwards; } @keyframes late-in { to { opacity: 1; } }',
     "", "content is invisible in the static frame"),
    ("missing slide key", LIST.replace(' data-key="points"', ""), "", "", "has no data-key"),
    ("layout does not match the template",
     '<section class="slide" data-slide-layout="end" data-key="fake-end"><div class="pad"><h2>Thank you</h2></div><p class="slide-number"></p></section>',
     "", "", "is declared but"),
    ("local composition without a reason",
     '<section class="slide" data-slide-layout="list" data-composition="local" data-key="local"><div class="pad"><p class="slide-title">Custom</p></div><p class="slide-number"></p></section>',
     "", "", "data-local-reason"),
    ("caption before the image",
     '<section class="slide s-figure" data-slide-layout="figure" data-key="cap"><div class="pad"><p class="slide-title">Frame</p><figure class="frame"><figcaption class="frag">Caption</figcaption><img class="frag media-contain" src="clip-poster.png" alt="Frame"></figure></div><p class="slide-number"></p></section>',
     "", "", "caption appears before its content"),
    ("QR as an image without a link",
     END.format(qr='<div class="qr-link"><div class="qr"><img src="clip-poster.png" alt="QR"></div></div>'),
     "", "", "inline svg"),
    ("animation pages the deck",
     STATEMENT.format(key="auto", body='<h2 class="type-hero jump">Statement</h2>') + LIST,
     "[data-reveal] .jump, [data-reveal].slide .jump { animation: nudge .2s; } @keyframes nudge { from { transform: translateY(1cqh); } }",
     "addEventListener('animationend', () => craftDeck.go(craftDeck.current + 1));",
     "animation switched the page"),
    ("content covers the panel",
     STATEMENT.format(key="cover", body='<h2 class="type-hero">Statement</h2><div class="cover-all"></div>'),
     ".slide { isolation: auto !important; } .cover-all { position: fixed; left: 0; right: 0; bottom: 0; height: 40vh; z-index: 50; background: var(--bg); }",
     "", "is covered by"),
    # Loaded narrow, the deck drops its H key. A resize from a wide load
    # never runs that code, so only a fresh load at each width catches it.
    ("H breaks when loaded narrow", GOOD, "",
     "if (innerWidth < 500) addEventListener('keydown', (event) => { if (event.key.toLowerCase() === 'h') event.stopImmediatePropagation(); }, true);",
     "at 390×844 the H key does not open the control panel"),
    ("hidden clip plays", GOOD,
     "", "setInterval(() => document.querySelectorAll('video').forEach((video) => video.play().catch(() => {})), 100);",
     "video on a hidden page is playing"),
    ("print loses a page", LIST, "@media print { .slide[data-print-page]:nth-child(3) { display: none !important; } }", "", "PDF with all reveals"),
    ("bento reveals in steps", BENTO.replace('<li class="bento-tile" style="--span:6">React</li>', '<li class="bento-tile frag" style="--span:6">React</li>'), "", "", "bento shows as one page"),
    ("bento tiles of different heights", BENTO, ".bento-tile:first-child { align-self: start; }", "", "bento tiles in one row have different heights"),
    ("counter wraps the number",
     METRIC.replace('class="scoreboard"', 'class="scoreboard" style="width:6cqw"').replace("12,400", "11 111"),
     "[data-count] { white-space: normal !important; font-variant-numeric: proportional-nums !important; }", "", "counter number takes"),
    ("decor under the text",
     STATEMENT.format(key="decor", body='<h2 class="type-hero">Statement</h2>'),
     ".slide { background: repeating-linear-gradient(45deg, rgb(40 0 90) 0 3px, transparent 3px 12px), var(--bg) !important; }",
     "", "warn:shows under the text"),
    ("text on a fill of its own color",
     STATEMENT.format(key="fade", body='<h2 class="type-hero">Statement</h2>'),
     ".slide { background: linear-gradient(var(--craft-text), var(--craft-text)) !important; }",
     "", 'on its real backdrop is 1.00:1, needs 3:1: "Statement"'),
    ("data series collide", GOOD, ":root, :root[data-theme] { --craft-data-amber: var(--craft-accent-mark); }", "", "too close to tell apart"),
    ("muted role too faint", GOOD, ":root, :root[data-theme] { --craft-muted: color-mix(in oklch, var(--craft-text) 25%, var(--craft-bg)); }", "", "muted labels on the page"),
    ("role is not a color", GOOD, ":root, :root[data-theme] { --craft-data-green: not-a-color; }", "", "--craft-data-green is not a color"),
    ("quiet text on the accent fill too faint", GOOD, ":root, :root[data-theme] { --craft-on-accent-muted: rgb(255 255 255 / .6); }", "", "quiet text on the accent fill"),
]

# Source rules the static check catches without a browser.
STATIC_CASES: list[tuple[str, str, str, str]] = [
    ("manual line break", STATEMENT.format(key="br", body='<h2 class="type-hero">First<br>second</h2>'), "", "manual <br>"),
    ("custom motion policy", LIST, "@media (prefers-reduced-motion: reduce) { .bullets { opacity: 1; } }", "prefers-reduced-motion"),
    ("plain space in counter", METRIC.replace("12,400", "12 400"), "", "plain space"),
    ("counter without group separator", METRIC.replace("12,400", "12400"), "", "no group separator"),
    ("clip loads at once", DEMO.replace('preload="none" ', ""), "", "without preload"),
]


def build(root: Path, name: str, slides: str, css: str = "", js: str = "", delivery: str = "local") -> Path:
    project = root / name.replace(" ", "-")
    if delivery == "local":
        scaffold(project, "slides", "deck", "State check")
    else:
        subprocess.run([sys.executable, str(ROOT / "scripts/scaffold.py"), str(project), "--surface", "slides",
                        "--template", "deck", "--title", "State check", "--delivery", delivery], check=True, capture_output=True)
    for item in MEDIA.iterdir():
        shutil.copy2(item, project / item.name)
    index = project / "index.html"
    document = index.read_text(encoding="utf-8")
    marker = "\n</div>\n</div>\n"
    assert marker in document, "the starter changed the .slides structure"
    document = document.replace(marker, "\n" + slides + marker, 1)
    if css:
        (project / "local.css").write_text(css, encoding="utf-8")
        document = document.replace("</head>", '<link rel="stylesheet" href="local.css">\n</head>', 1)
    if js:
        (project / "local.js").write_text(js, encoding="utf-8")
        document = document.replace("</body>", '<script src="local.js"></script>\n</body>', 1)
    index.write_text(document, encoding="utf-8")
    return index


# Each broken deck runs only the pass that is meant to catch it; the source
# checks run every time. The good deck runs every pass.
CASE_PASSES = {
    "text clipped by container": "frames",
    "reveal shifts shown content": "frames",
    "animation with a final frame reaches the end in static mode": "frames,motion",
    "content appears only with motion": "frames",
    "QR as an image without a link": "frames",
    "animation pages the deck": "motion",
    "content covers the panel": "phone",
    "H breaks when loaded narrow": "panel",
    "hidden clip plays": "video",
    "print loses a page": "print",
    "bento tiles of different heights": "frames",
    "counter wraps the number": "motion",
    "decor under the text": "frames",
    "text on a fill of its own color": "frames",
    "data series collide": "",
    "muted role too faint": "",
    "role is not a color": "",
    "quiet text on the accent fill too faint": "",
}


def probe(index: Path, passes: str | None = None) -> dict:
    command = [node(), str(PROBE), str(index)]
    if passes is not None:
        command += ["--passes", passes]
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, timeout=600)
    assert result.returncode in (0, 1), f"the probe crashed with {result.returncode}: {result.stderr}{result.stdout[-600:]}"
    report = json.loads(result.stdout)
    # The exit status tells a caller whether the deck failed without reading the report.
    assert result.returncode == (1 if report["errors"] else 0), f"exit status {result.returncode} with {len(report['errors'])} errors"
    return report


def run_case(root: Path, case: tuple[str, str, str, str, str | None]) -> str:
    name, slides, css, js, expected = case
    report = probe(build(root, name, slides, css, js), None if expected is None and name == "good deck" else CASE_PASSES.get(name, ""))
    messages = [item["message"] for item in report["errors"]]
    if expected is None:
        assert not messages, f"{name}: the good deck failed:\n" + "\n".join(messages)
        if name == "good deck":
            assert report["pdf"] == {"steps": len(report["pages"]), "final": report["sources"]}, f"{name}: wrong PDF {report['pdf']}"
        videos = [item for item in report["warnings"] if item["kind"] == "video"]
        assert not videos, f"{name}: video warnings: {videos}"
        decor = [item for item in report["warnings"] if item["kind"] == "contrast"]
        assert not decor, f"{name}: decor warnings on a clean deck: {decor}"
    elif expected.startswith("warn:"):
        # Decor under text warns; the run fails only on real contrast.
        warnings = [item["message"] for item in report["warnings"]]
        assert any(expected[5:] in message for message in warnings) and not messages, f"{name}: expected only warning \"{expected[5:]}\", got errors:\n" + "\n".join(messages) + "\nwarnings:\n" + "\n".join(warnings)
    else:
        assert any(expected in message for message in messages), f"{name}: expected error \"{expected}\", got:\n" + "\n".join(messages or ["no errors"])
    return name


# Interface text colors that the old rgb()-only parser skipped, so a 1:1
# contrast passed. Each case: CSS for the text and its backdrop, and whether
# the page check must report low contrast.
COLOR_CASES = [
    ("oklch text on a close oklch backdrop", "body { background: oklch(0.32 0.02 250); } p { color: oklch(0.36 0.02 250); }", True),
    ("color-mix text that fades into the page", "body { background: oklch(0.95 0 0); } p { color: color-mix(in oklch, oklch(0.2 0 0) 8%, oklch(0.95 0 0)); }", True),
    ("oklch backdrop under a solid gradient", "p { color: oklch(0.5 0.1 30); background: linear-gradient(oklch(0.52 0.1 30), oklch(0.52 0.1 30)); }", True),
    ("readable oklch text", "body { background: oklch(0.2 0 0); } p { color: oklch(0.97 0 0); }", False),
]


def check_interface_colors(root: Path) -> None:
    pages = []
    for name, css, _ in COLOR_CASES:
        project = root / name.replace(" ", "-")
        project.mkdir()
        index = project / "index.html"
        index.write_text(
            '<!doctype html><html lang="en" data-theme="dark"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f"<title>Colors</title><style>body {{ margin: 0; font: 16px sans-serif; }} {css}</style>"
            '<main data-craft-layout="interface"><h1 style="color: inherit">Colors</h1><p>Body text in a modern color syntax</p></main></html>',
            encoding="utf-8",
        )
        pages.append(index)
    result = subprocess.run([node(), str(ROOT / "scripts/page_check.mjs"), *map(str, pages)], cwd=ROOT, text=True, capture_output=True, timeout=300)
    assert result.returncode == 0, result.stderr
    for (name, _, low), checked in zip(COLOR_CASES, json.loads(result.stdout)):
        found = [item for viewport in checked["viewports"] for item in viewport["contrast"] if "Body text" in item]
        assert bool(found) == low, f"{name}: expected {'low' if low else 'enough'} contrast, the page check reported {found or 'nothing'}"
        print(f"✓ {name}")


def check_cdn_pinning(root: Path) -> None:
    """A web deck that loads a CDN script without a version fails at runtime too.

    The script tag is added from local.js, so the static check never sees it.
    --offline fails each request in the browser, so nothing goes out.
    """
    for name, url, expected in (
        ("unpinned cdn script", "https://unpkg.com/lodash/lodash.min.js", "unpinned CDN request"),
        ("pinned cdn script", "https://unpkg.com/lodash@4.17.21/lodash.min.js", None),
    ):
        script = f"const tag = document.createElement('script'); tag.src = {json.dumps(url)}; document.head.append(tag);"
        index = build(root, name, LIST, js=script, delivery="web")
        result = subprocess.run([node(), str(PROBE), str(index), "--passes", "", "--offline"], cwd=ROOT, text=True, capture_output=True, timeout=600)
        assert result.returncode in (0, 1), f"{name}: the probe crashed: {result.stderr}{result.stdout[-600:]}"
        report = json.loads(result.stdout)
        network = [item["message"] for item in report["errors"] if item["kind"] == "network"]
        if expected:
            assert any(expected in message and url in message for message in network), f"{name}: expected \"{expected}\", got: {network or 'no network errors'}"
        else:
            assert not report["errors"], f"{name}: the pinned script failed: {report['errors']}"
        print(f"✓ {name}")


# Shared cases for the pinning rule in craft.json: check_project.pinned() and
# the network check of deck_probe.mjs must give the same answer for each URL.
SHA = "0123456789abcdef0123456789abcdef01234567"
CDN_CASES = (
    ("https://unpkg.com/lodash@4.17.21/lodash.min.js", True),
    ("https://unpkg.com/@scope/pkg@1.2.3/dist/x.js", True),
    ("https://unpkg.com/three@0.160.0", True),
    ("https://unpkg.com/lodash/lodash.min.js", False),
    ("https://unpkg.com/example/assets@1.2.3/icon.svg", False),
    ("https://unpkg.com/lodash/foo@1.2.3/bar.js", False),
    ("https://unpkg.com/@scope/pkg/x@1.2.3/y.js", False),
    ("https://cdn.jsdelivr.net/npm/dayjs@1.11.10/dayjs.min.js", True),
    ("https://cdn.jsdelivr.net/npm/@scope/pkg@1.2.3-beta.1/+esm", True),
    ("https://cdn.jsdelivr.net/npm/dayjs/dayjs.min.js", False),
    ("https://cdn.jsdelivr.net/gh/user/repo@v1.2.3/file.js", True),
    (f"https://cdn.jsdelivr.net/gh/user/repo@{SHA}/file.js", True),
    ("https://cdn.jsdelivr.net/gh/user/repo@main/file.js", False),
    ("https://cdn.jsdelivr.net/combine/npm/lodash@4.17.21,npm/dayjs@1.11.10", True),
    ("https://cdn.jsdelivr.net/combine/npm/lodash@4.17.21/lodash.min.js,gh/user/repo@abc1234/x.js", True),
    ("https://cdn.jsdelivr.net/combine/npm/lodash,npm/dayjs@1.11.10", False),
    ("https://cdn.jsdelivr.net/combine/npm/dayjs@1.11.10,npm/lodash", False),
    ("https://fonts.googleapis.com/css2?family=Inter", True),
)


def check_cdn_rule_parity(root: Path) -> None:
    """The static check and the probe read one pinning rule from craft.json and agree on every case."""
    from urllib.parse import urlsplit

    from check_project import pinned

    for url, expected in CDN_CASES:
        parts = urlsplit(url)
        assert pinned(parts.hostname, parts.path) == expected, f"check_project: {url} should be {'pinned' if expected else 'unpinned'}"
    urls = [url for url, _ in CDN_CASES]
    script = f"for (const url of {json.dumps(urls)}) {{ const tag = document.createElement('script'); tag.src = url; document.head.append(tag); }}"
    index = build(root, "cdn rule parity", LIST, js=script, delivery="web")
    result = subprocess.run([node(), str(PROBE), str(index), "--passes", "", "--offline"], cwd=ROOT, text=True, capture_output=True, timeout=600)
    assert result.returncode in (0, 1), f"cdn rule parity: the probe crashed: {result.stderr}{result.stdout[-600:]}"
    report = json.loads(result.stdout)
    messages = [item["message"] for item in report["errors"] if item["kind"] == "network"]
    flagged = {url for url in urls if any(f"unpinned CDN request: {url}. " in message for message in messages)}
    expected = {url for url, ok in CDN_CASES if not ok}
    assert flagged == expected, f"deck_probe.mjs disagrees with check_project: flagged {sorted(flagged)}, expected {sorted(expected)}"
    print("✓ the static check and the probe pin CDN URLs the same way")
def check_release_radius(root: Path) -> None:
    """A fractional data-release-videos still releases a clip that is far behind.

    2.5 counts as 2 pages. The clip sits on page 4, and by page 9 it is 5
    pages back, so it must be released.
    """
    statement = lambda key: STATEMENT.format(key=key, body=f'<h2 class="type-hero">{key}</h2>')
    slides = "\n".join([statement("one"), statement("two"), DEMO, *(statement(f"after-{n}") for n in range(6))])
    index = build(root, "release radius", slides)
    document = index.read_text(encoding="utf-8")
    assert '<div class="deck">' in document, "the starter changed the .deck element"
    index.write_text(document.replace('<div class="deck">', '<div class="deck" data-release-videos="2.5">', 1), encoding="utf-8")
    script = """
import { launch } from '%s';
const page = await launch();
try {
  await page.navigate(process.argv[1] + '#1', "document.readyState === 'complete' && Boolean(window.craftDeck && window.craftMedia)");
  const clip = "craftMedia.state().find((item) => item.page === 4)";
  await page.evaluate('craftDeck.go(4)');
  const warmed = await page.until(`${clip}.readyState > 0`, { timeout: 5000 });
  for (let n = 5; n <= 9; n += 1) {
    await page.evaluate(`craftDeck.go(${n})`);
    await page.until(`craftDeck.current === ${n}`, { timeout: 1000 });
    await page.evaluate('new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))');
  }
  const released = await page.until(`${clip}.released`, { timeout: 1000 });
  console.log(JSON.stringify({ warmed, released, radius: await page.evaluate('craftMedia.radius.release') }));
} finally {
  await page.close();
}
""" % (ROOT / "scripts/cdp.mjs").as_uri()
    result = subprocess.run([node(), "--input-type=module", "-e", script, index.as_uri()], cwd=ROOT, text=True, capture_output=True, timeout=120)
    seen = json.loads(result.stdout or "{}")
    assert seen.get("warmed") and seen.get("released") and seen.get("radius") == 2, f"a fractional release radius kept the clip loaded: {seen} {result.stderr}"
    print("✓ a fractional release radius still releases a distant clip")


def check_fast_failures(root: Path) -> None:
    """A probe that throws and a page that never gets ready fail at once."""
    project = root / "probe-throws"
    project.mkdir()
    index = project / "index.html"
    index.write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Throws</title>'
        "<main><p>Text</p></main>"
        "<script>Element.prototype.getBoundingClientRect = () => { throw Error('rect is broken'); };</script></html>",
        encoding="utf-8",
    )
    started = time.monotonic()
    result = subprocess.run([node(), str(ROOT / "scripts/page_check.mjs"), str(index)], cwd=ROOT, text=True, capture_output=True, timeout=120)
    took = time.monotonic() - started
    assert result.returncode != 0 and "rect is broken" in result.stderr, f"the probe error was not reported: {result.stdout}{result.stderr}"
    assert took < 30, f"page_check.mjs took {took:.0f} s to report a probe error"
    print("✓ an error in the page probe is reported at once")
    script = """
import { launch } from '%s';
const page = await launch();
try {
  await page.navigate(process.argv[1], 'false', { timeout: 500 });
  console.log('loaded');
} catch (failure) {
  console.log('threw: ' + failure.message);
} finally {
  await page.close();
}
""" % (ROOT / "scripts/cdp.mjs").as_uri()
    result = subprocess.run([node(), "--input-type=module", "-e", script, index.as_uri()], cwd=ROOT, text=True, capture_output=True, timeout=60)
    assert result.stdout.startswith("threw:") and "did not load" in result.stdout, f"navigate() ignored its timeout: {result.stdout}{result.stderr}"
    print("✓ navigate() throws when the page never gets ready")


def check_session_endpoint(outer: BrowserSession) -> None:
    """An inner session gives CRAFT_CDP_ENDPOINT back on close and on a crash."""
    inner = BrowserSession()
    assert os.environ.get("CRAFT_CDP_ENDPOINT") == inner.endpoint != outer.endpoint
    inner.close()
    assert os.environ.get("CRAFT_CDP_ENDPOINT") == outer.endpoint, "closing an inner session dropped the outer endpoint"
    # A session whose helper died: its output ends without a goodbye. A
    # stand-in process keeps a real Chromium from being orphaned here.
    crashed = BrowserSession.__new__(BrowserSession)
    waiting = [threading.Event(), {}]
    crashed.__dict__.update(
        _previous=outer.endpoint, endpoint="ws://ended", _lock=threading.Lock(), _pending={1: waiting}, _ended=False,
        process=SimpleNamespace(stdout=io.StringIO("")),
    )
    os.environ["CRAFT_CDP_ENDPOINT"] = crashed.endpoint
    crashed._read()
    assert os.environ.get("CRAFT_CDP_ENDPOINT") == outer.endpoint, "a session that died kept its endpoint in the environment"
    assert waiting[0].is_set() and crashed._ended, "a session that died left a request waiting"
    print("✓ a browser session restores CRAFT_CDP_ENDPOINT")


def main() -> None:
    if not QR:
        print("! qrencode not found: checking the good deck without a QR")
    # One Chromium for the whole run. The session sets CRAFT_CDP_ENDPOINT, so
    # every deck_probe.mjs and page_check.mjs below opens a fresh browser
    # context in it instead of starting a browser of its own.
    session = BrowserSession.shared()
    with tempfile.TemporaryDirectory(prefix="craft-probe-") as directory:
        root = Path(directory)
        check_session_endpoint(session)
        check_interface_colors(root)
        check_cdn_pinning(root)
        check_cdn_rule_parity(root)
        check_release_radius(root)
        check_fast_failures(root)
        for name, slides, css, expected in STATIC_CASES:
            index = build(root, name, slides, css)
            result = subprocess.run([sys.executable, str(CHECK_PROJECT), str(index.parent), "--static-only"], cwd=ROOT, text=True, capture_output=True)
            assert result.returncode != 0 and expected in result.stderr, f"{name}: expected error \"{expected}\": {result.stdout}{result.stderr}"
            print(f"✓ {name}")
        for name, value in (("comma in counter", "12,400"), ("no-break space in counter", "12&nbsp;400")):
            index = build(root, name, METRIC.replace("12,400", value))
            result = subprocess.run([sys.executable, str(CHECK_PROJECT), str(index.parent), "--static-only"], cwd=ROOT, text=True, capture_output=True)
            assert result.returncode == 0, f"{name}: separator was rejected: {result.stdout}{result.stderr}"
            print(f"✓ {name}")
        # after-count joins the counter's click and stays hidden until the count ends.
        note = METRIC.replace('</div>\n  </div>', '</div>\n    <p class="type-note frag" data-frag="after-count">Note</p>\n  </div>', 1).replace('data-count>', 'data-count data-count-duration="1500">', 1)
        index = build(root, "after count", METRIC.replace('data-key="numbers"', 'data-key="lead"') + note)
        # The note must stay hidden while the 1500 ms counter runs and show once it ends.
        script = """
import { launch } from '%s';
const page = await launch();
try {
  await page.navigate(process.argv[1] + '?motion=show#4', "document.readyState === 'complete' && Boolean(window.craftDeck)");
  const seen = await page.evaluate(`(async () => {
    const note = () => getComputedStyle(document.querySelector('.slide[data-active] [data-frag=after-count]')).visibility;
    craftDeck.go(5);
    const started = performance.now();
    const early = note();
    while (note() !== 'visible' && performance.now() - started < 5000) await new Promise((resolve) => setTimeout(resolve, 10));
    return { early, late: note(), waited: Math.round(performance.now() - started), total: craftDeck.total };
  })()`);
  console.log(JSON.stringify(seen));
} finally {
  await page.close();
}
""" % (ROOT / "scripts/cdp.mjs").as_uri()
        result = subprocess.run([node(), "--input-type=module", "-e", script, index.as_uri()], cwd=ROOT, text=True, capture_output=True, timeout=120)
        seen = json.loads(result.stdout or "{}")
        assert seen.get("early") == "hidden" and seen.get("late") == "visible" and seen.get("waited", 0) >= 1000, f"after-count did not wait for the counter: {seen} {result.stderr}"
        mapped = subprocess.run([sys.executable, str(ROOT / "scripts/deck_map.py"), str(index.parent), "--json"], text=True, capture_output=True)
        assert len(json.loads(mapped.stdout)) == seen["total"] == 5, f"deck_map and deck.js disagree on after-count: {mapped.stdout} {seen}"
        print("✓ after-count waits for the counter")
        # --only walks just the named slide: a clipped statement elsewhere goes unseen.
        index = build(root, "only", LIST + STATEMENT.format(key="clip", body='<div style="height:4cqh;overflow:hidden"><h2 class="type-hero">A long statement that does not fit the given height</h2></div>'))
        scoped = subprocess.run([node(), str(PROBE), str(index), "--passes", "frames", "--only", "points"], cwd=ROOT, text=True, capture_output=True, timeout=600)
        assert scoped.returncode == 0 and not json.loads(scoped.stdout)["errors"], f"--only walked other slides: {scoped.stdout}{scoped.stderr}"
        assert probe(index, "frames")["errors"], "the clipped statement was not caught without --only"
        named = subprocess.run([node(), str(PROBE), str(index), "--passes", "frames", "--only", "clip"], cwd=ROOT, text=True, capture_output=True, timeout=600)
        assert named.returncode == 1 and any("text clipped" in item["message"] for item in json.loads(named.stdout)["errors"]), f"--only skipped the named slide: {named.stdout}{named.stderr}"
        empty = subprocess.run([node(), str(PROBE), str(index), "--passes", "frames", "--only", ""], cwd=ROOT, text=True, capture_output=True, timeout=600)
        assert empty.returncode != 0 or "--only needs slide keys" in empty.stdout, "an empty --only walked nothing and passed"
        print("✓ --only walks only the named slides")
        with ThreadPoolExecutor(max_workers=4) as pool:
            for name in pool.map(lambda case: run_case(root, case), CASES):
                print(f"✓ {name}")
    session.close()
    print("Done: the state check catches past breakages and passes the good deck")


if __name__ == "__main__":
    main()
