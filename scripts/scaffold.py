#!/usr/bin/env python3
"""Creates a Craft project from the starter of the chosen format."""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHARED = ROOT / "assets" / "shared"
INTERFACES = ROOT / "assets" / "interfaces"
SLIDES = ROOT / "assets" / "slides"
LANGUAGE_TAG = re.compile(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*")
FONT_FACE = re.compile(r"@font-face\s*\{[^}]*\}\n?")
WEB_FONT_LINKS = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">\n'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
    '<link rel="stylesheet" href="https://fonts.googleapis.com/css2'
    '?family=Geologica:wght@300..700&amp;family=Onest:wght@400..600&amp;display=swap">'
)


# Fixed control labels per language. references/russian.md lists the same words.
# Fixed control labels per language, one JSON file per base language tag.
LOCALES = SHARED / "locales"


def locale(lang: str) -> dict:
    path = LOCALES / f"{lang.split('-', 1)[0].lower()}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def escaped_title(value: str) -> str:
    # Braces become entities, so a title of {{BYLINE}} reads as text, not as a slot.
    return html.escape(value, quote=True).replace("{", "&#123;").replace("}", "&#125;")


PLACEHOLDER = re.compile(r"\{\{([A-Z][A-Z0-9_]*)\}\}")


def fill_placeholders(template: str, values: dict[str, str]) -> str:
    """Fills every placeholder in one pass, so no value is scanned for slots again."""
    return PLACEHOLDER.sub(lambda match: values.get(match.group(1), match.group(0)), template)


def copy_shared(target: Path, favicon: str, delivery: str) -> None:
    tokens = (SHARED / "tokens.css").read_text(encoding="utf-8")
    if delivery == "web":
        tokens = FONT_FACE.sub("", tokens)
    else:
        shutil.copytree(SHARED / "fonts", target / "fonts", dirs_exist_ok=True)
    (target / "tokens.css").write_text(tokens, encoding="utf-8")
    shutil.copy2(SHARED / favicon, target / "favicon.svg")


def apply_delivery(html: str, delivery: str, tokens_link: str) -> str:
    if delivery != "web":
        return html
    html = html.replace("<html lang=", '<html data-craft-delivery="web" lang=', 1)
    indent = html.split(tokens_link, 1)[0].rsplit("\n", 1)[1]
    links = WEB_FONT_LINKS.replace("\n", "\n" + indent)
    return html.replace(tokens_link, links + "\n" + indent + tokens_link, 1)


def scaffold_embedded(target: Path, template: str, name: str, title: str | None, lang: str | None) -> None:
    tag = "article" if template == "document" else "div"
    layout = ' class="reading"' if template == "document" else ""
    language = f' lang="{lang}"' if lang else ""
    heading = f"  <h1>{escaped_title(title)}</h1>\n" if title else ""
    content = f'<{tag} data-craft-content="{name}"{layout}{language}>\n{heading}</{tag}>\n'
    (target / "content.html").write_text(content, encoding="utf-8")
    (target / "assets").mkdir()


def scaffold_interface(target: Path, title: str, lang: str, delivery: str, template: str) -> None:
    copy_shared(target, "favicon-interface.svg", delivery)
    shutil.copy2(INTERFACES / "theme.css", target / "theme.css")
    shutil.copy2(INTERFACES / "theme.js", target / "theme.js")
    shutil.copy2(INTERFACES / "section-nav.js", target / "section-nav.js")

    starter = "starter-bare.html" if template == "bare" else "starter-index.html"
    html = (INTERFACES / starter).read_text(encoding="utf-8")
    if template == "document":
        # Share the icon sprite, localized toggle and asset links with blank.
        html = html.replace('class="workspace-head workspace-head--compact"', 'class="page-head"')
        html = html.replace("workspace-head__", "page-head__")
        html = html.replace('id="craft-content"', 'id="craft-content" class="reading"')
    html = html.replace('href="../shared/favicon-interface.svg"', 'href="favicon.svg"', 1)
    html = html.replace('href="../shared/tokens.css"', 'href="tokens.css"', 1)
    html = html.replace('lang="en"', f'lang="{lang}"', 1)
    theme = locale(lang).get("themeLabels")
    if theme:
        html = html.replace("data-theme-toggle ", f'data-theme-toggle data-label-dark="{theme["dark"]}" data-label-light="{theme["light"]}" ', 1)
    html = apply_delivery(html, delivery, '<link rel="stylesheet" href="tokens.css">')
    # The title goes in last, so no later text replacement can match inside it.
    html = fill_placeholders(html, {"TITLE": escaped_title(title)})
    (target / "index.html").write_text(html, encoding="utf-8")


def cover_slide() -> str:
    """The cover template with its slots still open. scaffold_slides fills them with the rest of the page."""
    fragment = (SLIDES / "fragments/cover.html").read_text(encoding="utf-8").rstrip()
    fragment = fragment.replace('data-slide-layout="cover">', 'data-slide-layout="cover" data-key="cover">', 1)
    return "\n".join("  " + line for line in fragment.splitlines())


def scaffold_slides(target: Path, title: str, lang: str, delivery: str, author: str | None) -> None:
    copy_shared(target, "favicon-slides.svg", delivery)
    # Highlighting is not copied here. compose.py adds it with the code fragment.
    for name in ("base.css", "theme.css", "deck.js", "media.js"):
        output_name = "slides.css" if name == "theme.css" else name
        shutil.copy2(SLIDES / name, target / output_name)

    html = (SLIDES / "starter/index.html").read_text(encoding="utf-8")
    replacements = {
        'href="../../shared/favicon-slides.svg"': 'href="favicon.svg"',
        'href="../../shared/tokens.css"': 'href="tokens.css"',
        'href="../base.css"': 'href="base.css"',
        'href="../theme.css"': 'href="slides.css"',
        'src="../deck.js"': 'src="deck.js"',
        'src="../media.js"': 'src="media.js"',
    }
    for source, output in replacements.items():
        html = html.replace(source, output, 1)
    if author:
        # A talk with an author opens with a cover. The title card stays for material without a speaker.
        html = re.sub(r'  <section class="slide s-title-card".*?</section>', lambda _: cover_slide(), html, count=1, flags=re.S)
    html = html.replace('lang="en"', f'lang="{lang}"', 1)
    labels = locale(lang)
    for source, output in labels.get("slideLabels", {}).items():
        html = html.replace(f'aria-label="{source}"', f'aria-label="{output}"')
    if labels.get("deckLabels"):
        html = html.replace('<div class="deck">', f"<div class=\"deck\" data-labels='{json.dumps(labels['deckLabels'], ensure_ascii=False, separators=(',', ':'))}'>", 1)
    html = apply_delivery(html, delivery, '<link rel="stylesheet" href="tokens.css">')
    # One pass over the finished template: a title of {{BYLINE}} stays text.
    html = fill_placeholders(html, {"TITLE": escaped_title(title), "BYLINE": escaped_title(author or "")})
    (target / "index.html").write_text(html, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("target", type=Path, help="New or empty target folder")
    parser.add_argument("--surface", choices=("interface", "slides"), default="interface")
    parser.add_argument("--template", choices=("blank", "document", "bare", "deck", "slides"),
                        help="interface: blank for tools, document for reading, bare for a legacy page without controls")
    parser.add_argument("--shell", choices=("standalone", "embedded"), default="standalone",
                        help="embedded writes only content.html and an assets directory")
    parser.add_argument("--name", help="unique embedded root name (defaults to the folder name)")
    parser.add_argument("--title", default=None)
    parser.add_argument("--author", help="slides: talk author. The deck opens with the cover slide instead of the title card")
    parser.add_argument("--lang")
    parser.add_argument("--delivery", choices=("local", "web"), default="local",
                        help="local: everything in the project folder. web: fonts from a CDN for publishing online")
    args = parser.parse_args()

    template = args.template or ("deck" if args.surface == "slides" else "blank")
    if template == "slides":
        template = "deck"
    if args.surface == "interface" and template not in ("blank", "document", "bare"):
        parser.error("the interface format supports the blank, document and bare templates")
    if args.author and args.surface != "slides":
        parser.error("--author works only with slides")
    if args.surface == "slides" and template != "deck":
        parser.error("the slides format supports the deck template")

    title = args.title or ("New presentation" if args.surface == "slides" else "New page")
    if args.lang is not None and not LANGUAGE_TAG.fullmatch(args.lang):
        parser.error("--lang must be a language tag, for example en or ru-RU")
    target = args.target.expanduser().resolve()
    if args.shell == "embedded":
        if template not in ("blank", "document") or args.delivery != "local":
            parser.error("embedded needs an interface blank or document template, with delivery supplied by the host")
        name = args.name if args.name is not None else target.name
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]*", name):
            parser.error("use --name with letters, digits, underscores or hyphens, starting with a letter")
    elif args.name is not None:
        parser.error("--name is for embedded content")
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"Will not overwrite a non-empty folder: {target}")
    target.mkdir(parents=True, exist_ok=True)

    if args.shell == "embedded":
        scaffold_embedded(target, template, name, args.title, args.lang)
        print(f"Created Craft content: {target / 'content.html'}")
        return
    args.lang = args.lang or "en"
    if args.surface == "slides":
        scaffold_slides(target, title, args.lang, args.delivery, args.author)
    else:
        scaffold_interface(target, title, args.lang, args.delivery, template)

    print(f"Created Craft {args.surface} project: {target / 'index.html'}")


if __name__ == "__main__":
    main()
