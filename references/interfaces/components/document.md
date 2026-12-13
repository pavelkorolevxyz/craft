# Document building blocks

## Reading column

For embedded documents follow [integration](../integration.md). For a standalone document start with `scaffold.py <folder> --surface interface --template document --title "…"`. The title and theme switch share one header. Add a `section` fragment for each question inside the existing `.reading` container. Omit `SECTION_SUMMARY` when the first paragraph answers the heading.

```html
<section class="section">
  <div class="section-head"><h2>What changed?</h2></div>
  <div class="prose"><p>State the finding and the comparison period.</p></div>
  <figure>
    <!-- Insert the chart or a .table-scroll here. -->
    <figcaption>Give the source, units or sample limits here.</figcaption>
  </figure>
  <div class="prose"><p>Explain what the evidence supports.</p></div>
</section>
```

Title, text, table and caption share one 51 rem column. Check both edges. Keep a wide table inside `.table-scroll` and a figure directly inside the section. Use a full-width workspace if comparing many columns is the main task.

For a title with one decisive phrase, wrap that phrase in `em` inside the existing `h1`. Let the title wrap naturally. Add `.reading--steps` to `.reading` only when section order matters. The numbers follow section order. See the [full example](../../../catalog/interfaces/report.html).

Group consecutive paragraphs, subheads and lists in one `.prose`. It sets their rhythm and leaves the outer spacing to the section. Keep controls and data components outside it.

## Mixed layouts

For a custom layout in `bare` or a document area inside a tool, choose just the blocks you need.

| Class | Purpose |
|---|---|
| `.split` | Unequal columns. Other geometry needs a local class |
| `.stack` | Vertical group with `--stack-gap` |
| `.document-band` | Full-width band with padding around a readable text column |
| `.document-block` | Standalone bounded block, centered as a whole |
| `.document-block--framed` | Border extends past the text column by the inner padding |
| `.prose` | Line length for text, not a width cap for a workspace |
| `.equal-panels`, `.equal-panel` | Matching dividers across neighbor panels via `subgrid` |

```html
<div class="equal-panels chart-grid">
  <article class="equal-panel">
    <header class="equal-panel__head">Title</header>
    <div class="equal-panel__body">Content</div>
    <footer class="equal-panel__foot">Total</footer>
  </article>
</div>
```

The three zones align only neighbors in one row. A single panel and a vertical stack keep their natural height. Do not use document classes on a dashboard or a work tool.
