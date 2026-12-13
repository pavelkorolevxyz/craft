# Interface integration

Choose who owns the page before creating files. Choose the content layout separately. A report can be a whole page, one article in a host or a section of an existing template.

| Context | Workflow |
|---|---|
| An existing template, route or component is available | Existing. Edit its content slot in place |
| The deliverable is markup to insert elsewhere | Embedded. Generate a portable root |
| The deliverable opens on its own | Standalone. Follow the [shell](shell.md) rules |

## Existing

1. Read the host template, one neighboring example, the styles and the build instructions. Locate the editable source, its content slot, the heading above it and the styles and scripts already loaded.
2. Use the host's generator if it has one. Keep its wrappers, routing, metadata, navigation, theme, fonts and asset paths. Skip Craft scaffolding. Work in the source template or component. Leave generated files to the build.
3. Match the host's width, gutters, heading levels and scroll owner. Use the host's components first. Apply Craft's layout and hierarchy within that space. If only tokens are shared, use local classes with those roles. Never import the whole page theme into an unrelated stylesheet for one block.
4. Keep local controls with their data. If the host builds a contents list from section headings, supply stable section IDs and let the host build navigation.
5. Use the host's build and checks. Verify the assembled page, including surrounding controls, focus and theme changes. A partial alone cannot prove the integration.

## Embedded

```bash
python3 scripts/scaffold.py ./traffic --shell embedded --template document
python3 scripts/compose.py ./traffic --fragment section \
  --set SECTION_ID=traffic-results --set SECTION_TITLE="Results" \
  --html 'SECTION_CONTENT=<div class="prose"><p>Results go here.</p></div>'
python3 scripts/compose.py ./traffic --list-dependencies
python3 scripts/preview.py ./traffic --width 360
python3 scripts/check_project.py ./traffic --full
```

Use `document` for an article with reading typography, `blank` for a tool or a block. Both produce `content.html` and an empty `assets/` directory. Legacy `bare` generates a complete HTML page. Omit `--title` to inherit the page heading. Pass it only when the host delegates its single `h1`. Omit `--lang` to inherit language.

- The folder name or `--name` identifies the root, for example `data-craft-content="traffic"`. Start with a letter and use letters, digits, hyphens or underscores. Keep one root and explicit closing tags. Prefix IDs, fragment links, control targets and radio group names with the instance name. Give each instance its own name.
- The host supplies a main landmark, outer spacing, common styles, fonts and theme. A Craft host loads tokens before the interface theme. Include the markup before initializing components. Load each listed script once after the markup. The dependency list covers registered components. Declare custom dependencies separately.
- Put optional local rules in `content.css`. Prefix selectors with the named root. No resets on the document, global element rules or viewport-sized shells. The root is an inline-size container named `craft-slot`. Use container queries for local breakpoints.
- Put optional behavior in `content.js`. Load it after the root. Keep state and DOM lookups local, including keyboard handling. Use the host's lifecycle for dynamic mounting and cleanup.
- Reference local files under `assets/`. When inserting markup, resolve those URLs relative to the destination page. Keep paths unique across blocks.

```css
[data-craft-content="traffic"] .results { display: grid; gap: var(--space-4); }
@container craft-slot (min-width: 42rem) {
  [data-craft-content="traffic"] .results { grid-template-columns: 2fr 1fr; }
}
```

```js
(() => {
  const root = document.querySelector('[data-craft-content="traffic"]');
  if (!root) return;
  const results = root.querySelector(".results");
  // Attach the block's behavior here.
})();
```

Preview prints a local file URL for a snapshot outside the source. Use `--output` with a new or empty folder to keep it. Rebuild after edits. The checker uses a temporary host and the normal interface checks. Also test a narrow slot in a wide window and two instances together. Look for duplicate titles, control targets that cross roots, page overflow and styles leaking into neighboring content.
