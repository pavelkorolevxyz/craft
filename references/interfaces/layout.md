# Page geometry

## Start with the first decision

Finish one sentence before choosing components. "The reader needs to ___, using ___." Put that evidence or control just below the title. A title names the subject. A lede earns its line by adding scope, a finding or a constraint. Skip it when the next block already says the same thing.

| First task | Starter | Order on the page |
|---|---|---|
| Understand a finding | `document` | Title, finding, supporting figure, interpretation and limits. See [document](components/document.md) |
| Compare or find records | `blank` | Compact title, filters, result count and full-width table or chart. Keep comparison values on a common axis |
| Select and inspect | `blank` | Compact title, `split-workspace` with list and related details. Selection rules in [master-detail](components/master-detail.md) |
| Create or edit | `blank` | Title, related fields grouped by decision, validation beside inputs, actions after the last field. Size the form to its inputs |
| Embed content | `--shell embedded` or edit in place | Follow the [integration rules](integration.md) and the host's heading hierarchy |

Standalone starters already have a header. Compose into `#craft-content`. Mix modes locally. In a report, let a wide table scroll inside the text column. A tool can explain a result in a short `.prose` block.

## Compose the screen

1. Choose one main left edge. Full-width tools share `--gutter`. A section supplies its own inset. Nesting sections or putting a full-width filter bar inside one doubles it.
2. Group by meaning. Use a heading and space for a subgroup, a `.section` and divider for a new question. Use `.section--tight` around dense data. A frame encloses a unit that can stand alone. Leave a group gap before the next rule.
3. Share a row only when the reader uses both parts together. Put a short summary above a growing feed. For two comparable panels use `.equal-panels` and `.equal-panel` to align headers, bodies and totals. A catalog of titles and dates stays a list of rows.
4. Keep an action beside the object it changes. Page tools belong in the header, filters just above results, row actions in the row. Give the result count one home. A metric strip earns space only when its values change the decision.
5. Give each boundary one owner. Use collapsed table borders and one line per grid join. A heading owns the gap below it. A broad reset on the following list can erase its top margin. The validator checks for stuck headings.

## Test the transition

- Read the source order as one column. Keep labels next to values and the explanation next to its figure. Let tools wrap together before they crowd the title. Avoid fixed heights for variable text.
- Resize through intermediate widths as well as 1440, 390 and 320 px. Try the longest real title and value, an empty result and a full list. The first useful row or paragraph should be visible without scrolling on a typical screen.
- The page scrolls vertically. Give an independent editor or queue a bounded height, accessible name and keyboard access. Use `overscroll-behavior: contain` only there or the wheel can stall. Return to page flow on mobile. Keep sideways scrolling local to a [wide table](components/tables.md).
- Follow one action from trigger to visible result and back by keyboard. In a stacked workspace bring details into view on explicit open. Arrow keys should keep the list in view.

## Local data

Embed small datasets. Under `file://` load large data with a plain local script instead of fetching JSON. Use JavaScript for interaction. Persist state in the URL or local storage only when it helps repeat work.
