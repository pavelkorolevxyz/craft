#!/usr/bin/env python3
"""Builds a reproducible gallery for reviewing every Craft format."""

from __future__ import annotations

import argparse
import html
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from lib import ROOT, BrowserSession, scaffold_matrix


@dataclass(frozen=True)
class Shot:
    project: str
    name: str
    width: int
    height: int
    suffix: str = ""


SHOT_LABELS = {
    "interface-starter": "Minimal interface starter",
    "interface-report": "Document with a comparison table",
    "interface-report-mobile": "Document on a phone",
    "interface-bare-light": "Bare interface starter · light theme",
    "interface-bare-dark": "Bare interface starter · dark theme",
    "interface-showcase-light": "Component gallery · light theme",
    "interface-showcase-dark": "Component gallery · dark theme",
    "interface-catalog-dark": "Interface catalog · dark theme",
    "interface-catalog-mobile": "Interface catalog · mobile screen",
    "interface-catalog-light": "Interface catalog · light theme",
    "catalog-atoms-dark": "Atoms · partial row · dark theme",
    "catalog-atoms-light": "Atoms · partial row · light theme",
    "catalog-atoms-mobile": "Atoms · mobile screen",
    "catalog-organisms-dark": "Organisms · two cells in the last row",
    "slides-starter": "Minimal deck",
    "slides-catalog-cover": "Slide catalog · title layout",
    "slides-catalog-content": "Slide catalog · contents",
    "slides-catalog-code": "Slide catalog · accent code highlighting",
    "slides-catalog-parts": "Slide catalog · parts of a whole in the light theme",
    "slides-catalog-recording": "Slide catalog · mobile recording",
    "slides-catalog-grid": "Slide catalog · grid overview",
    "slides-case-study-metrics": "Lead number with two supporting values",
    "slides-case-study-cover": "How a Craft deck gets built · cover",
    "slides-case-study-grid": "How a Craft deck gets built · linked overview",
    "slides-case-study-recording": "How a Craft deck gets built · mobile recording",
    "slides-delivery-demo-cover": "Stage, phone and paper · cover",
}

# Every shot names its theme, so the render does not depend on the system color scheme.
# Static motion captures the final frame of each reveal.
SHOTS = (
    Shot("report", "interface-report", 1100, 1160, "?theme=light"),
    Shot("report", "interface-report-mobile", 390, 1200, "?theme=dark"),
    Shot("interface-blank", "interface-starter", 1440, 900, "?theme=dark"),
    Shot("interface-bare", "interface-bare-light", 1440, 900, "?theme=light"),
    Shot("interface-bare", "interface-bare-dark", 1440, 900, "?theme=dark"),
    Shot("interface-showcase", "interface-showcase-light", 1440, 900, "?theme=light"),
    Shot("interface-showcase", "interface-showcase-dark", 1440, 900, "?theme=dark"),
    Shot("interface-catalog", "interface-catalog-dark", 1440, 900, "?theme=dark"),
    Shot("interface-catalog", "interface-catalog-mobile", 390, 844, "?theme=dark"),
    Shot("interface-catalog", "interface-catalog-light", 1440, 900, "?theme=light"),
    Shot("catalog-grid", "catalog-atoms-dark", 1200, 1200, "?theme=dark"),
    Shot("catalog-grid", "catalog-atoms-light", 1200, 1200, "?theme=light"),
    Shot("catalog-grid", "catalog-atoms-mobile", 390, 844, "?theme=dark"),
    Shot("catalog-grid", "catalog-organisms-dark", 900, 1200, "?theme=dark"),
    Shot("slides-deck", "slides-starter", 1280, 720, "?motion=static&theme=dark#1"),
    Shot("slides-catalog", "slides-catalog-cover", 1280, 720, "?motion=static&theme=dark#1"),
    Shot("slides-catalog", "slides-catalog-content", 1280, 720, "?motion=static&theme=dark#5"),
    Shot("slides-catalog", "slides-catalog-code", 1280, 720, "?motion=static&theme=dark#25"),
    Shot("slides-catalog", "slides-catalog-parts", 1280, 720, "?motion=static&theme=light#38"),
    Shot("slides-catalog", "slides-catalog-recording", 390, 844, "?motion=static&theme=dark#1"),
    Shot("slides-catalog", "slides-catalog-grid", 1440, 900, "?motion=static&theme=dark&view=grid#1"),
    Shot("slides-case-study", "slides-case-study-metrics", 1280, 720, "?motion=static&theme=dark#layout-set/3"),
    Shot("slides-case-study", "slides-case-study-cover", 1280, 720, "?motion=static&theme=light#1"),
    Shot("slides-case-study", "slides-case-study-grid", 1440, 900, "?motion=static&theme=light&view=grid#1"),
    Shot("slides-case-study", "slides-case-study-recording", 390, 844, "?motion=static&theme=light#4"),
    Shot("slides-delivery-demo", "slides-delivery-demo-cover", 1280, 720, "?motion=static&theme=light#1"),
)


def screenshot(source: Path, target: Path, width: int, height: int, suffix: str) -> None:
    BrowserSession.shared().shot(source.as_uri() + suffix, target, width, height)
    assert target.is_file() and target.stat().st_size > 4_000, f"empty screenshot {target}"


def write_gallery(output: Path, rendered: list[tuple[Shot, Path]]) -> None:
    figures = "\n".join(
        f'<figure><img src="{html.escape(path.name)}" alt="{html.escape(SHOT_LABELS[shot.name])}">'
        f'<figcaption>{html.escape(SHOT_LABELS[shot.name])} · {shot.width}×{shot.height}</figcaption></figure>'
        for shot, path in rendered
    )
    document = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Craft render check</title>
<style>
  * {{ box-sizing: border-box }}
  body {{ margin: 0; padding: 24px; color: #eee; background: #111; font: 14px/1.5 system-ui }}
  h1 {{ margin: 0 0 24px; font-size: 28px }}
  main {{ display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,420px),1fr)); gap: 24px }}
  figure {{ margin: 0; border: 1px solid #333; background: #181818 }}
  img {{ display: block; width: 100%; height: auto }}
  figcaption {{ padding: 10px 12px; border-top: 1px solid #333; color: #aaa }}
</style>
<h1>Craft render check</h1><main>{figures}</main></html>"""
    (output / "index.html").write_text(document, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/render")
    parser.add_argument("--clean", action="store_true", help="Delete the target folder first")
    args = parser.parse_args()
    output = args.output.expanduser().resolve()
    if args.clean and output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="craft-render-") as directory:
        projects = scaffold_matrix(Path(directory))
        sources = {
            **{key: path / "index.html" for key, path in projects.items()},
            "interface-catalog": ROOT / "catalog/interfaces/sheet.html",
            "report": ROOT / "catalog/interfaces/report.html",
            "interface-showcase": ROOT / "catalog/interfaces/showcase.html",
            "catalog-grid": ROOT / "tests/fixtures/interface-catalog-grid.html",
            "slides-catalog": ROOT / "catalog/slides/index.html",
            "slides-case-study": ROOT / "catalog/slides/case-study.html",
            "slides-delivery-demo": ROOT / "catalog/slides/delivery-demo.html",
        }
        # The session renders up to four pages at once, each in a fresh
        # browser context, so the order of the shots does not matter.
        def render(shot: Shot) -> tuple[Shot, Path]:
            target = output / f"{shot.name}.png"
            screenshot(sources[shot.project], target, shot.width, shot.height, shot.suffix)
            return shot, target

        pdf = output / "slides.pdf"
        with ThreadPoolExecutor(max_workers=4) as pool:
            printed = pool.submit(BrowserSession.shared().pdf, sources["slides-catalog"].as_uri(), pdf, 1280, 720)
            rendered = list(pool.map(render, SHOTS))
            printed.result()
        for _, target in rendered:
            print(f"✓ {target.relative_to(output.parent)}")
        assert pdf.stat().st_size > 30_000
        write_gallery(output, rendered)

    print(f"Done: review gallery at {output / 'index.html'}")


if __name__ == "__main__":
    main()
