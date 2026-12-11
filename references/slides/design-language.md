# Slide visual language

See [selection](selection.md), [mechanics](authoring.md) and [charts](charts.md).

## Stage and scale

- Use the fixed 16:9 stage. Keep content at least `1.4cqw`. Split material that fails at 390 px.
- Use a neutral or accent background. Keep panels local.
- Keep the title top left and number bottom right. On covers, keep the title clear of the diagonal lanes.
- Caption full-bleed images only to add context.
- One visible URL per slide, with a working [QR code](qr.md).

## Theme roles

Shared limits on color, fonts and motion are in [identity](../identity.md). Local roles:

| Role | Purpose |
|---|---|
| `--accent` | Readable red text |
| `--accent-mark` | A saturated dot, line or outline |
| `--accent-fill` | A fill under white text |
| `.surface-accent` | An accent fill with quiet roles already swapped: quiet text takes `--on-accent-muted`, not transparency over white |
| `.surface-panel`, `.surface-code` | A local neutral surface, the background of real code |

## Type and composition

| Class | Job |
|---|---|
| `.type-hero` | The dominant claim |
| `.type-title`, `.type-heading` | Main and local headings |
| `.type-lede`, `.type-note` | A large explanation; a source or a caveat only when the audience needs it, see [selection](selection.md) |
| `.type-metric` | A number that proves the claim |
| `.slide-title`, `.content-block` | Slide title, a local heading with an explanation |
| `.stack`, `.cluster`, `.columns` | Vertical group, row, columns |
| `.content-aside` | A `.9fr / 1.1fr` split, more room on the right |
| `.content-aside--separated` | A wider gap when the main material has labels on the right |
| `.place-center`, `.place-fill`, `.bleed-x` | Centering, filling, bleeding to the edges |
| `.frame`, `.media-contain`, `.media-cover` | Media area, fit inside, fill with cropping |
| `.placeholder` | Only a temporary stand-in inside `.frame`, `.photo` or `.shot` |
| `.qr`, `.qr-link`, `.handle` | A QR code, a code with its URL, a contact line |

Reuse the roles instead of a new font size and caption style per layout. A local class changes the geometry of one composition. Its CSS lives next to the deck, not in the shared theme. Inline styles may carry data properties like `style="--value:68%"`, but not layout.

## Content

| Construct | How it looks |
|---|---|
| `.bullets`, `.plain-list` | Numbers for order, dots for peers. Short lists without notes use larger type. Check the longest row |
| `.scoreboard` | Two to four labeled values. Put `.is-focus` on one column if needed. Use `.scoreboard--lead` for three short numbers (up to two digits each), the main one first |
| `.data-table` | Unfilled header with one rule. Align each number with its header |
| `.steps` | Numbered actions without a time axis |
| `.timeline` | Dated events or periods; `.is-current` means the real current state, not a position in order |
| `.flow` | Equal rectangular nodes with one centered line; a link fills the gap and its arrowhead touches the node edge |
| `.s-visual-compare` | Two comparable images, captions on top, a shared scale. As in every comparison, the right side sits on the accent fill |
| `.wipe` | A wipe: `.wipe-before` and `.wipe-after` in one area, `.wipe-label` on top, the edge moves to `--wipe` |
| `.code` | Readable source with the argument's lines highlighted |
| `.code-run` | A typed command: `data-run-commands` lines are typed, output appears line by line |
| `.bento` | `.bento-row` rows of `.bento-tile` tiles with width `--span`, one `.is-accent` per the claim |
| `.iterations` | The current `.iteration.is-current` large, earlier `.iteration` items beside it |
| `.shot--scroll` | A fixed `.shot-head` and a scrolling `.shot-body` |

Two parallel nodes that meet again go in one `.flow-step` as `.flow-branch` with two `.flow-node`. `.flow-node--accent` gives a permanent fill, not a moving focus. The conditions for accents and reveals are in the [selection rules](selection.md). Do not assign them because an example looks that way.
