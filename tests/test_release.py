#!/usr/bin/env python3
"""Checks the release archives and the commands from an unpacked Craft package."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from html import unescape as html_unescape
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from lib import ROOT, BrowserSession, chromium_env

FORBIDDEN_PARTS = {"tests", "docs", "examples", "output", "artifacts"}
# Written out here instead of imported from build.py, so a command that the
# references tell agents to run cannot drop out of both lists at once.
RUNTIME_SCRIPTS = {
    "lib.py", "craft.json", "scaffold.py", "compose.py", "check_project.py", "page_probe.js",
    "page_check.mjs", "cdp.mjs", "deck_probe.mjs", "contrast.mjs", "qr.py", "deck_map.py",
    "release.py", "bundle.py", "embedded.py", "preview.py",
}
INTERFACE_DOCS = {"index.html", "sheet.html", "getting-started.html", "foundations.html", "atoms.html", "molecules.html", "organisms.html", "templates.html", "pages.html", "report.html"}


def digest(path: Path) -> str:
    value = hashlib.sha256()
    value.update(path.read_bytes())
    return value.hexdigest()


def execute(root: Path, *arguments: str | Path) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [str(argument) for argument in arguments],
        cwd=root,
        env=chromium_env(),
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, f"command failed: {' '.join(map(str, arguments))}\n{result.stdout}\n{result.stderr}"
    return result


def check_entries(archive: Path) -> list[str]:
    with zipfile.ZipFile(archive) as package:
        names = package.namelist()
        for name in names:
            path = PurePosixPath(name)
            assert not path.is_absolute() and ".." not in path.parts, f"unsafe path in {archive.name}: {name}"
            relative = path.parts[1:]
            assert not (FORBIDDEN_PARTS & set(relative)), f"forbidden path in {archive.name}: {name}"
            assert "specimen" not in path.name and not path.name.startswith("test_"), f"test file in {archive.name}: {name}"
        return names


def run_bundle(bundler: Path, project: Path, *flags: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, *flags, str(bundler), str(project)], text=True, capture_output=True)


def check_bundle(bundler: Path, project: Path, root: Path) -> None:
    """Edge cases of bundle.py, run against the copy from the release."""
    (project / "media").mkdir()
    (project / "media/LOGO.PNG").write_bytes((ROOT / "tests/fixtures/media/clip-poster.png").read_bytes())
    (project / "late.js").write_text("document.body.dataset.late = 'yes';\n", encoding="utf-8")
    (project / "mod.js").write_text("const end = '</SCRIPT>';\nexport {};\n", encoding="utf-8")
    (project / "extra.css").write_text('/* note */ .x::after { content: "/* kept */"; }\n', encoding="utf-8")
    index = project / "index.html"
    original = index.read_text(encoding="utf-8")
    extra = (
        '<a href="mailto:me@example.com">Mail</a> <a href="other.html">Next page</a>'
        "<img src='media/LOGO.PNG' alt='Logo'>"
        '<script src="late.js" defer></script><script type="module" src="mod.js"></script>'
    )
    index.write_text(original.replace("</head>", '<link rel="stylesheet" href="extra.css">\n</head>')
                     .replace("</main>", extra + "</main>"), encoding="utf-8")
    result = run_bundle(bundler, project)
    assert result.returncode == 0, result.stdout + result.stderr
    text = (project / "index.single.html").read_text(encoding="utf-8")
    assert 'href="mailto:me@example.com"' in text and 'href="other.html"' in text, "bundle changed page links"
    assert 'src="data:image/png;base64,' in text, "an uppercase .PNG in single quotes was not inlined"
    assert re.search(r'<script src="data:text/javascript;base64,[^"]+" defer>', text), "a defer script lost defer"
    assert '<script type="module">' in text and "<\\/SCRIPT>" in text and "</SCRIPT>" not in text, "a module script lost its type or </SCRIPT> was not escaped"
    assert "/* note */" not in text and '"/* kept */"' in text, "CSS comments were not stripped safely"
    assert text.count("@font-face") == 2, "Cyrillic fonts were inlined into a page with no Cyrillic text"
    single = root / "bundle-single"
    single.mkdir()
    (single / "index.html").write_text(text, encoding="utf-8")
    execute(root, sys.executable, bundler.parent / "check_project.py", single, "--static-only")

    index.write_text(original.replace("</main>", "<p>\u041f\u0440\u0438\u0432\u0435\u0442</p></main>"), encoding="utf-8")
    assert run_bundle(bundler, project).returncode == 0
    assert (project / "index.single.html").read_text(encoding="utf-8").count("@font-face") == 4, "Cyrillic fonts were dropped from a page with Cyrillic text"

    # Cyrillic written as character references, in text and in an attribute, still keeps the Cyrillic faces.
    for cyrillic in ("<p>&#1046;</p>", "<p>&#x416;</p>", '<p title="&#x416;">x</p>'):
        index.write_text(original.replace("</main>", cyrillic + "</main>"), encoding="utf-8")
        result = run_bundle(bundler, project)
        assert result.returncode == 0, result.stderr
        assert (project / "index.single.html").read_text(encoding="utf-8").count("@font-face") == 4, f"Cyrillic fonts dropped for {cyrillic}"

    # A data: URL in srcset keeps its comma, a slot-like comment in the text
    # does not crash, and inline <style> loses comments like a linked sheet.
    pixel = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAHnOcQAAAAABJRU5ErkJggg=="
    index.write_text(original.replace("</main>", (
        f'<img src="{pixel}" srcset="{pixel} 1x, {pixel} 2x" alt="">'
        "<p>/*craft-font-face:0*/</p>"
        "<style>/* url(missing.png) */ .y { background: url( 'data:image/svg+xml,<svg/*k*/>') }</style>"
    ) + "</main>"), encoding="utf-8")
    result = run_bundle(bundler, project)
    assert result.returncode == 0, result.stderr
    text = (project / "index.single.html").read_text(encoding="utf-8")
    assert "<p>/*craft-font-face:0*/</p>" in text, "text that looks like a font slot changed"
    assert "missing.png" not in text and "<svg/*k*/>" in text, "inline <style> comments were not stripped safely"

    # Broken input fails with a message, also under python -O where asserts vanish.
    for broken, message in (
        ("<img src='missing.png' alt=''>", "asset not found: missing.png"),
        ('<img src="media/LOGO.PNG" srcset="media/LOGO.PNG 2x" alt="">', 'srcset="media/LOGO.PNG 2x"'),
        ('<video src="media/clip.webm"></video>', 'src="media/clip.webm"'),
        ('<style>@import "x.css";</style>', "@import is not supported"),
    ):
        index.write_text(original.replace("</main>", broken + "</main>"), encoding="utf-8")
        for flags in ((), ("-O",)):
            result = run_bundle(bundler, project, *flags)
            assert result.returncode != 0 and message in result.stderr and "Traceback" not in result.stderr, f"{broken} {flags}: {result.stderr}"
    index.write_text(original, encoding="utf-8")


# Added to a copy of a docs page. It sets a new title once the page has
# loaded and docs.js has filled every example code block, and the session
# dump waits for that title.
READY = (
    "<script>addEventListener('load', () => {"
    "const filled = () => [...document.querySelectorAll('[data-preview-code]')].every((code) => code.firstChild);"
    "const wait = () => (filled() ? (document.title += ' (ready)') : setTimeout(wait, 10)); wait();"
    "});</script></body>"
)


def dump_docs(page: Path, width: int) -> str:
    """The DOM of a docs page from the archive, read in the shared browser."""
    html = page.read_text(encoding="utf-8")
    probe = page.with_name(f"__ready-{page.name}")
    probe.write_text(html.replace("</body>", READY, 1), encoding="utf-8")
    title = re.search(r"<title>([^<]*)</title>", html)
    try:
        return BrowserSession.shared().dump(probe.as_uri(), width, 900, html_unescape(title.group(1)) if title else "")
    finally:
        probe.unlink(missing_ok=True)


def check_output_guards(root: Path) -> None:
    """build.py and pages.py refuse to replace the checkout or a folder they did not write."""
    build = ROOT / "scripts/build.py"
    pages = ROOT / "scripts/pages.py"
    for command in (
        [build, "--clean", "--output", ROOT],
        [build, "--clean", "--output", ROOT / "assets"],
        [build, "--clean", "--output", ROOT / "catalog/slides"],
        [build, "--clean", "--output", ROOT.parent],
        [pages, "--out", ROOT, "--repository", "o/n"],
        [pages, "--out", ROOT / "site", "--repository", "o/n"],
    ):
        result = subprocess.run([sys.executable, *map(str, command)], cwd=root, text=True, capture_output=True)
        assert result.returncode != 0 and "refusing" in result.stderr, f"{command}: {result.stdout}{result.stderr}"
    assert (ROOT / "assets/shared/tokens.css").is_file() and (ROOT / "site/index.html").is_file()

    foreign = root / "foreign"
    foreign.mkdir()
    (foreign / "keep.txt").write_text("mine", encoding="utf-8")
    for command in ([build, "--clean", "--output", foreign], [pages, "--out", foreign, "--repository", "o/n"]):
        result = subprocess.run([sys.executable, *map(str, command)], cwd=root, text=True, capture_output=True)
        assert result.returncode != 0 and "refusing to replace" in result.stderr, result.stdout + result.stderr
        assert (foreign / "keep.txt").is_file(), "a folder without the marker was removed"

    # A folder the build made itself is replaced, and stale archives stay out of SHA256SUMS.
    own = root / "own-dist"
    execute(root, sys.executable, build, "--clean", "--output", own)
    (own / "craft-old.zip").write_bytes(b"stale")
    execute(root, sys.executable, build, "--output", own)
    sums = (own / "SHA256SUMS").read_text(encoding="utf-8")
    assert "craft-old.zip" not in sums and sums.count(".zip") == 3, sums
    execute(root, sys.executable, build, "--clean", "--output", own)
    assert not (own / "craft-old.zip").exists()

    # The site build replaces its own folder, and every local link on the home page resolves there.
    if shutil.which("magick") or shutil.which("convert"):
        site = root / "site"
        for _ in range(2):
            execute(root, sys.executable, pages, "--out", site, "--repository", "o/n")
        home = (site / "index.html").read_text(encoding="utf-8")
        links = re.findall(r'(?:href|src)="([^"#:]+)"', home)
        assert any(link.startswith("catalog/") for link in links), "the home page has no sample links"
        missing = [link for link in links if not (site / link).is_file()]
        assert not missing, f"broken links on the built home page: {missing}"
    # A folder with only a manifest.json of another tool is not old build output.
    private = root / "private"
    private.mkdir()
    (private / "manifest.json").write_text('{"private":true}', encoding="utf-8")
    result = subprocess.run([sys.executable, build, "--clean", "--output", private], cwd=root, text=True, capture_output=True)
    assert result.returncode != 0 and "refusing to replace" in result.stderr, result.stdout + result.stderr
    assert (private / "manifest.json").is_file(), "a foreign manifest.json folder was removed"
    # Output of an older build.py, made before the marker, is still replaced.
    legacy = root / "legacy-dist"
    shutil.copytree(own, legacy)
    (legacy / ".craft-build").unlink()
    execute(root, sys.executable, build, "--clean", "--output", legacy)
    assert (legacy / ".craft-build").is_file()
    # A file in place of the output folder stops with a message, not a traceback.
    blocker = root / "dist-file"
    blocker.write_text("x", encoding="utf-8")
    for flags in ((), ("--clean",)):
        result = subprocess.run([sys.executable, build, *flags, "--output", blocker], cwd=root, text=True, capture_output=True)
        assert result.returncode != 0 and "not a folder" in result.stderr and "Traceback" not in result.stderr, result.stderr

    # pages.py expands ~ in --out instead of writing to ./~.
    home = root / "home"
    (home / "site").mkdir(parents=True)
    (home / "site/keep.txt").write_text("mine", encoding="utf-8")
    result = subprocess.run([sys.executable, pages, "--out", "~/site", "--repository", "o/n"], cwd=root, text=True,
                            capture_output=True, env={**os.environ, "HOME": str(home)})
    assert result.returncode != 0 and str(home / "site") in result.stderr, result.stdout + result.stderr
    assert not (root / "~").exists(), "pages.py wrote into a folder named ~"
    # A site an older pages.py wrote, with its folders, counts as its own.
    sys.path.insert(0, str(pages.parent))
    from pages import is_legacy_site
    old_site = root / "old-site"
    for folder in ("assets", "catalog", "images"):
        (old_site / folder).mkdir(parents=True)
    (old_site / "index.html").write_text("<!doctype html>", encoding="utf-8")
    (old_site / ".nojekyll").write_text("", encoding="utf-8")
    names = {path.name for path in old_site.iterdir()}
    assert is_legacy_site(old_site, names), "an old site with folders was not recognized"
    assert not is_legacy_site(old_site, names | {"keep.txt"}), "a site with extra files was taken as old output"
    print("✓ build.py and pages.py keep the checkout and foreign folders")


def check_release_guards(release: Path, root: Path) -> None:
    """release.py keeps --name inside --out and never replaces the project it packs."""
    talk = root / "talk"
    talk.mkdir()
    (talk / "index.html").write_text("<!doctype html><html lang=\"en\"><title>Talk</title><body><p>Talk</p></body></html>", encoding="utf-8")
    # The project is an unpacked release, so it has the manifest release.py writes.
    (talk / "manifest.json").write_text('{"craft": "1", "files": {}, "source": {}}', encoding="utf-8")

    def release_run(*arguments: str | Path, cwd: Path = root) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, release, *map(str, arguments), "--skip-check"], cwd=cwd, text=True, capture_output=True)

    for arguments, cwd in (
        ((".", "--out", "sub", "--name", "../talk"), talk),
        ((talk, "--out", root / "out", "--name", "../escaped"), root),
        ((talk, "--out", root / "out", "--name", "."), root),
        ((talk, "--out", root / "out", "--name", "a/b"), root),
    ):
        result = release_run(*arguments, cwd=cwd)
        assert result.returncode != 0 and "--name" in result.stderr and "Traceback" not in result.stderr, result.stdout + result.stderr
        assert (talk / "index.html").is_file(), f"release.py {arguments} removed the project"
    assert not (root / "escaped").exists() and not (root / "escaped.zip").exists(), "--name wrote outside --out"

    (root / "out").mkdir(exist_ok=True)
    (root / "out/file-stage").write_text("x", encoding="utf-8")
    result = release_run(talk, "--out", root / "out", "--name", "file-stage")
    assert result.returncode != 0 and "is a file" in result.stderr and "Traceback" not in result.stderr, result.stderr

    archive = root / "out/talk-ok.zip"
    for _ in range(2):
        result = release_run(talk, "--out", root / "out", "--name", "talk-ok")
        assert result.returncode == 0, result.stdout + result.stderr
    with zipfile.ZipFile(archive) as package:
        assert all(name.startswith("talk-ok/") for name in package.namelist()), package.namelist()
    print("✓ release.py keeps the release inside --out and the project intact")


# Files of a build with CRLF in text files, as a Windows checkout with
# core.autocrlf=true has them.
CRLF_SOURCES = ("LICENSE", "SKILL.md", "assets", "catalog", "references", "scripts")


def check_line_endings(root: Path) -> None:
    """The archives are the same when the checkout has CRLF line ends."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from build import TEXT_NAMES, TEXT_SUFFIXES

    copy = root / "crlf"
    copy.mkdir()
    converted = 0
    for name in CRLF_SOURCES:
        source = ROOT / name
        if source.is_dir():
            shutil.copytree(source, copy / name, ignore=shutil.ignore_patterns("__pycache__", "__probe-*", "__ready-*"))
        else:
            shutil.copy2(source, copy / name)
    for path in copy.rglob("*"):
        if path.is_file() and (path.suffix.lower() in TEXT_SUFFIXES or path.name in TEXT_NAMES):
            data = path.read_bytes()
            if b"\n" in data:
                path.write_bytes(data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
                converted += 1
    assert converted > 100, f"only {converted} text files got CRLF"
    execute(root, sys.executable, ROOT / "scripts/build.py", "--output", root / "lf-dist")
    execute(root, sys.executable, copy / "scripts/build.py", "--output", root / "crlf-dist")
    lf = (root / "lf-dist/SHA256SUMS").read_text(encoding="utf-8")
    crlf = (root / "crlf-dist/SHA256SUMS").read_text(encoding="utf-8")
    assert lf == crlf, f"archives differ with CRLF line ends:\n{lf}\n{crlf}"
    print("✓ archives do not depend on the line ends of the checkout")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    dist = args.dist.expanduser().resolve()
    manifest = json.loads((dist / "manifest.json").read_text(encoding="utf-8"))
    expected = manifest["packages"]
    assert set(expected) == {"craft-interface", "craft-slides", "craft-complete"}

    for package, metadata in expected.items():
        archive = dist / metadata["file"]
        names = check_entries(archive)
        assert archive.stat().st_size == metadata["bytes"]
        assert digest(archive) == metadata["sha256"]
        assert len(names) == metadata["entries"]
        interface_docs = {f"catalog/interfaces/{name}" for name in INTERFACE_DOCS}
        expected_catalogs = {
            "craft-interface": interface_docs,
            "craft-slides": {"catalog/slides/index.html", "catalog/slides/case-study.html"},
            "craft-complete": interface_docs | {"catalog/slides/index.html", "catalog/slides/case-study.html"},
        }[package]
        relative_names = {"/".join(PurePosixPath(name).parts[1:]) for name in names}
        assert expected_catalogs <= relative_names, f"{package}: public catalog missing"

    with tempfile.TemporaryDirectory(prefix="craft-release-") as directory:
        temporary = Path(directory)
        for package, surface in (("craft-interface", "interfaces"), ("craft-slides", "slides")):
            archive = dist / expected[package]["file"]
            with zipfile.ZipFile(archive) as bundle:
                bundle.extractall(temporary)
            package_root = temporary / package
            execute(ROOT, sys.executable, ROOT / "scripts/check_project.py", package_root / f"catalog/{surface}", "--static-only", "--resource-root", package_root)

        complete = dist / expected["craft-complete"]["file"]
        with zipfile.ZipFile(complete) as package:
            package.extractall(temporary)
        root = temporary / "craft-complete"
        scripts = root / "scripts"
        assert {path.name for path in scripts.iterdir() if path.is_file()} == RUNTIME_SCRIPTS
        # Same bytes no matter which system built the archive.
        with zipfile.ZipFile(complete) as package:
            assert all(info.create_system == 3 for info in package.infolist()), "archive entries do not say Unix"
        # One Chromium for the rest of the run. The session sets
        # CRAFT_CDP_ENDPOINT, so check_project.py from the archive opens its
        # pages in this browser too instead of starting one per call.
        session = BrowserSession.shared()
        # The pool and the session end before the temporary folder goes,
        # also when a check fails, so no job runs on deleted files.
        try:
            def check_docs(page: str) -> None:
                dumped = dump_docs(root / "catalog/interfaces" / page, 390 if page == "atoms.html" else 1440)
                assert "<main" in dumped and "Craft" in dumped, f"{page}: docs do not open from the archive"
                if page != "index.html":
                    assert "data-preview-code=\"\"" in dumped and "&lt;" in dumped, f"{page}: example code not generated from the archive"

            # The full check of both catalogs runs the archive's own scripts on
            # the archive's own files, so it is not a repeat of make smoke. These
            # checks run in the background while the project checks below go on.
            # The interfaces check starts after the dumps, because it reads every
            # file in the folder and the dumps add temporary pages there.
            def check_catalog(surface: str) -> None:
                execute(root, sys.executable, scripts / "check_project.py", root / f"catalog/{surface}", "--resource-root", root)

            def check_interfaces() -> None:
                list(pool.map(check_docs, ("index.html", "atoms.html", "organisms.html", "pages.html")))
                check_catalog("interfaces")

            with ThreadPoolExecutor(max_workers=6) as pool:
                jobs = [pool.submit(check_catalog, "slides"), pool.submit(check_interfaces)]
                try:
                    interface = temporary / "interface-project"
                    execute(root, sys.executable, scripts / "scaffold.py", interface, "--surface", "interface", "--title", "Release check")
                    execute(
                        root,
                        sys.executable,
                        scripts / "compose.py",
                        interface,
                        "--fragment", "section",
                        "--set", "SECTION_ID=release-section",
                        "--set", "SECTION_TITLE=Section",
                        "--set", "SECTION_SUMMARY=",
                        "--html", "SECTION_CONTENT=<p>Check</p>",
                    )
                    execute(root, sys.executable, scripts / "check_project.py", interface)
                    check_bundle(scripts / "bundle.py", interface, temporary)
                    print("✓ bundle.py from the archive packs a page into one file")
                    check_output_guards(temporary)
                    check_release_guards(scripts / "release.py", temporary)
                    check_line_endings(temporary)

                    slides = temporary / "slides-project"
                    execute(root, sys.executable, scripts / "scaffold.py", slides, "--surface", "slides", "--title", "Release check")
                    execute(
                        root,
                        sys.executable,
                        scripts / "compose.py",
                        slides,
                        "--fragment", "statement",
                        "--set", "STATEMENT=Main point",
                        "--key", "thesis",
                    )
                    execute(root, sys.executable, scripts / "check_project.py", slides)
                    for job in jobs:
                        job.result()
                finally:
                    # A failure above must not leave jobs queued behind it.
                    for job in jobs:
                        job.cancel()
        finally:
            session.close()

    print("Done: archives are safe, and an unpacked Craft creates, composes and checks projects on its own")


if __name__ == "__main__":
    main()
