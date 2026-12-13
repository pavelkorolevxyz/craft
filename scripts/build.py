#!/usr/bin/env python3
"""Builds reproducible Craft release archives with no external dependencies."""

from __future__ import annotations

import argparse
import json
import shutil
import zipfile
from pathlib import Path
from typing import Callable

from lib import MANIFEST, ROOT, sha256

DIST = ROOT / "dist"
# build.py writes this file into its output, so a later --clean knows the
# folder is its own and may be replaced.
BUILD_MARKER = ".craft-build"
# Sources at the top of the repository. An output never replaces them.
SOURCES = ("assets", "catalog", "references", "scripts", "site", "tests", ".git", ".github", ".claude")
# Names an older build.py left without a marker.
BUILD_OUTPUTS = {"craft-interface.zip", "craft-slides.zip", "craft-complete.zip", "manifest.json", "SHA256SUMS"}
# Archives are compared by SHA-256 across systems, so text files go in with LF
# line ends even from a checkout that has CRLF. The suffix decides what is text.
TEXT_SUFFIXES = {
    ".css", ".html", ".js", ".mjs", ".json", ".md", ".py", ".svg", ".txt", ".vtt", ".xml", ".yml", ".yaml",
}
TEXT_NAMES = {"LICENSE"}
FORBIDDEN_RELEASE_PARTS = {"tests", "docs", "examples", "output", "artifacts"}
RUNTIME_SCRIPTS = (
    "scripts/lib.py",
    "scripts/craft.json",
    "scripts/scaffold.py",
    "scripts/compose.py",
    "scripts/embedded.py",
    "scripts/preview.py",
    "scripts/check_project.py",
    "scripts/page_probe.js",
    "scripts/page_check.mjs",
    "scripts/cdp.mjs",
    "scripts/deck_probe.mjs",
    "scripts/contrast.mjs",
    "scripts/qr.py",
    "scripts/deck_map.py",
    "scripts/release.py",
    "scripts/bundle.py",
)


# Browser tests write a short-lived copy of a catalog page next to it, so its
# relative links resolve. A build that runs at the same time must not pick it up.
TEMP_PREFIXES = ("__probe-",)


def files_under(*roots: str) -> list[Path]:
    files: set[Path] = set()
    for value in roots:
        path = ROOT / value
        if path.is_file():
            files.add(path)
        elif path.is_dir():
            files.update(
                item for item in path.rglob("*")
                if item.is_file() and "__pycache__" not in item.parts and item.suffix not in {".pyc", ".pyo"}
                and not item.name.startswith(TEMP_PREFIXES)
            )
        else:
            raise FileNotFoundError(value)
    return sorted(files, key=lambda item: item.relative_to(ROOT).as_posix())


def validate_release_files(package: str, files: list[Path]) -> None:
    for source in files:
        relative = source.relative_to(ROOT)
        assert not (FORBIDDEN_RELEASE_PARTS & set(relative.parts)), f"{package}: forbidden path in release: {relative}"
        assert "specimen" not in source.name, f"{package}: test catalog got into the release: {relative}"
    assert any("fragments" in source.parts for source in files), f"{package}: release has no shared fragments"


def check_output(target: Path) -> None:
    """Stops when target is the checkout, a source folder, or holds either."""
    target = target.resolve()
    protected = [ROOT] + [ROOT / name for name in SOURCES]
    for path in protected:
        if target == path or target in path.parents:
            raise SystemExit(f"refusing to write into {target}: it is or contains {path}")
        if path != ROOT and path in target.parents:
            raise SystemExit(f"refusing to write into {target}: it is inside the source {path}")


def is_build_manifest(path: Path) -> bool:
    """True when path is a manifest.json with the fields build.py writes."""
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(manifest, dict) or manifest.get("name") != MANIFEST["name"]:
        return False
    packages = manifest.get("packages")
    if not isinstance(manifest.get("version"), str) or not isinstance(packages, dict) or not packages:
        return False
    for name, package in packages.items():
        if not isinstance(package, dict) or package.get("file") != f"{name}.zip":
            return False
        if not {"bytes", "sha256", "entries"} <= package.keys():
            return False
    return True


def is_legacy_build(target: Path, names: set[str]) -> bool:
    """True when target looks like the output of a build.py from before the marker.

    It holds only archive names as files, and its manifest.json is a Craft
    build manifest. A stray manifest.json of some other tool does not count.
    """
    return (
        "manifest.json" in names
        and names <= BUILD_OUTPUTS
        and all((target / name).is_file() for name in names)
        and is_build_manifest(target / "manifest.json")
    )


def replace_output(target: Path, marker: str, legacy: Callable[[Path, set[str]], bool] | None = None) -> None:
    """Empties target for a fresh build, and only when an earlier run of the tool made it.

    A non-empty folder must hold the marker file, or pass the legacy check
    for what an older version of the tool wrote without a marker.
    """
    check_output(target)
    if target.exists():
        if not target.is_dir():
            raise SystemExit(f"output is not a folder: {target}")
        names = {path.name for path in target.iterdir()}
        if names and marker not in names and not (legacy and legacy(target, names)):
            raise SystemExit(f"refusing to replace {target}: it is not empty and has no {marker} file from an earlier build. Remove it by hand or pick another folder")
        shutil.rmtree(target)
    target.mkdir(parents=True)
    (target / marker).write_text("Written by Craft. The folder is replaced on the next build.\n", encoding="utf-8")


def write_archive(target: Path, package: str, files: list[Path]) -> None:
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for source in files:
            relative = source.relative_to(ROOT).as_posix()
            info = zipfile.ZipInfo(f"{package}/{relative}", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            # Unix as the creating system with fixed modes, so the archive is
            # byte for byte the same on every operating system.
            info.create_system = 3
            info.external_attr = (0o755 if source.suffix == ".py" else 0o644) << 16
            archive.writestr(info, archive_bytes(source))


def archive_bytes(source: Path) -> bytes:
    """The bytes of source as they go into an archive, with LF line ends in text files."""
    data = source.read_bytes()
    if source.suffix.lower() in TEXT_SUFFIXES or source.name in TEXT_NAMES:
        data = data.replace(b"\r\n", b"\n")
    return data


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DIST)
    parser.add_argument("--clean", action="store_true")
    args = parser.parse_args()
    output = args.output.expanduser().resolve()
    if args.clean:
        replace_output(output, BUILD_MARKER, is_legacy_build)
    else:
        check_output(output)
        if output.exists() and not output.is_dir():
            raise SystemExit(f"output is not a folder: {output}")
        fresh = not output.exists() or not any(output.iterdir())
        output.mkdir(parents=True, exist_ok=True)
        if fresh:
            # Only a folder the build starts from empty becomes its own.
            (output / BUILD_MARKER).touch()

    common = ["LICENSE", "assets/shared", "references/identity.md", "references/surfaces.md"]
    packages = {
        "craft-interface": files_under(*common, "assets/interfaces", "references/interfaces", "catalog/interfaces"),
        "craft-slides": files_under(*common, "assets/slides", "references/slides", "catalog/slides"),
        "craft-complete": files_under(
            "LICENSE",
            "SKILL.md",
            "assets",
            "catalog",
            "references",
            *RUNTIME_SCRIPTS,
        ),
    }

    release: dict[str, object] = {
        "name": MANIFEST["name"],
        "version": MANIFEST["version"],
        "packages": {},
    }
    package_data: dict[str, object] = release["packages"]  # type: ignore[assignment]
    built: list[Path] = []
    for name, files in packages.items():
        validate_release_files(name, files)
        if name == "craft-complete":
            packaged_scripts = {path.relative_to(ROOT).as_posix() for path in files if "scripts" in path.parts}
            assert packaged_scripts == set(RUNTIME_SCRIPTS), "craft-complete: wrong set of runtime commands"
        archive = output / f"{name}.zip"
        write_archive(archive, name, files)
        built.append(archive)
        package_data[name] = {
            "file": archive.name,
            "bytes": archive.stat().st_size,
            "sha256": sha256(archive),
            "entries": len(files),
        }
        print(f"✓ {archive.name}")

    manifest = output / "manifest.json"
    manifest.write_text(json.dumps(release, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    checksums = output / "SHA256SUMS"
    checksums.write_text(
        "".join(f"{sha256(path)}  {path.name}\n" for path in sorted(built)),
        encoding="utf-8",
    )
    print(f"Done: release built in {output}")


if __name__ == "__main__":
    main()
