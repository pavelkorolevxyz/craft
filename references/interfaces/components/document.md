# Document building blocks

## Reading column

Start with `scaffold.py <folder> --surface interface --template document --title "…"`. The title and theme switch share one header. Add a `section` fragment for each question inside the existing `.reading` container. Omit `SECTION_SUMMARY` when the first paragraph answers the heading.

```html
<section class="section">
  <div class="section-head"><h2>What changed?</h2></div>
  <div class="prose"><p>State the finding and the comparison period.</p></div>
  <figure class="reading-wide">
    <!-- Insert the chart or a .table-scroll here. -->
    <figcaption>Give the source, units or sample limits here.</figcaption>
  </figure>
  <div class="prose"><p>Explain what the evidence supports.</p></div>
</section>
```

The heading, body and next paragraph share a 42 rem column. Place a wide figure directly in the section so it can use the outer band. Keep a small exhibit in the column by omitting `.reading-wide`. A caption travels with the figure. State the implication once in the text. See [the live report](../../../catalog/interfaces/pages.html#report).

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
