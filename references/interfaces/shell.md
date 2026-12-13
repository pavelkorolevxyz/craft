# Page shell

For a standalone page use `blank` for tools and `document` for reading. Legacy `bare` is a full page with a title and theme loader, without controls. For fragments see [integration](integration.md).

## Frame and theme

The `blank` starter opens with `.workspace-head--compact`: `h1` on the left, page tools on the right, the theme toggle last. Add a `.workspace-head__lede` under the title only when the current state needs explanation. Page-wide controls live in the header, sections in `.tabs--page` below it. With `data-craft-shell`, the validator requires a working toggle.

The `document` starter opens with a `.page-head`. Its `.page-head__main` holds the title. Add a short `.page-head__lede` there if it tells the reader what changed or what the report covers. The `.page-head__tools` slot holds the theme switch. The empty `#craft-content.reading` receives sections.

Both starters supply the only `h1`. Edit it in place. Adding a second header with `compose.py` duplicates the title. In `bare`, replace the existing header before adding another.

A custom theme button: `data-theme-toggle`, `aria-pressed="false"`, classes `.button--stable .button--icon .theme-switch` and SVG labels `.button__label--rest`, `.button__label--pressed`. `theme.js` sets its name and tooltip.

## Action feedback

Show the result of a click, selection or key press at once, in view. Do not silently redraw a panel off screen. If list and details stacked into one column, open the details at the row or move the user there. A hidden `aria-live` does not replace a visible status. Test every action at 320 px.
