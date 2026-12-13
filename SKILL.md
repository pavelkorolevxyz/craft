---
name: craft
description: "Craft HTML pages, embedded content and slide decks."
---

# Craft

1. Pick the format. Use `slides` for talks and `interface` for pages or blocks. See the [format map](references/surfaces.md).
2. Read the shared [identity rules](references/identity.md) and the [build and check workflow](references/workflow.md). If the material is in Russian, also read [material in Russian](references/russian.md).
3. Follow only the chosen branch below. Open a reference from the "by content" list only if the material has that content. Do not read the catalog or references ahead of time.

## Slides

Before HTML, read the [talk outline](references/slides/narrative.md) and [choosing a layout](references/slides/selection.md), then the [visual language](references/slides/design-language.md) and the [mechanics](references/slides/authoring.md). Get the chosen fragment's contract from `compose.py --list-placeholders`.

By content:
- numeric chart: [charts](references/slides/charts.md);
- animation, number counter: [motion and numbers](references/slides/motion.md);
- video, screen recording, photo, or a demo from a subject that already has its own markup: [video and images](references/slides/media.md);
- source code: [code on a slide](references/slides/code.md);
- a URL shown on screen: [QR code](references/slides/qr.md);
- feedback on the deck or handing it to the organizer: [edits and release](references/slides/review.md).

## Interface

Choose integration first. For a host template or a portable fragment read [integration](references/interfaces/integration.md). For a standalone page read [shell](references/interfaces/shell.md).

Read the [page layout](references/interfaces/layout.md), the [visual language](references/interfaces/design-language.md) and the [component index](references/interfaces/components.md). Follow only relevant component links.

If the material will be printed or saved as PDF, read [print](references/interfaces/print.md).

## Another format or extending the system

Read the [extension rules](references/extending.md). Level theory, catalog internals and releases are not needed for a normal build.
