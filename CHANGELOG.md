# Changelog

## Unreleased

### Interfaces

- Use `--shell embedded` with `blank` or `document` for a content fragment that inherits the host's theme. `compose.py --list-dependencies` lists shared scripts. `preview.py` and `check_project.py` wrap the fragment in a disposable host.
- The integration guide covers editing existing templates in place. Legacy `bare` still produces a complete page.

- `scaffold.py --surface interface --template document` creates a report or guide with a title, a theme switch and a reading column. The title, text, figures and tables share the same edges. Wide tables scroll within the column.
- Documents use a larger type scale that adjusts to the screen and print. Use `em` in the title to highlight a key phrase and `.reading--steps` to number sections in a sequence.
- Report tables keep their headers on the page background with a thin rule below. Use `.data-table--text` to align a final column of descriptions to the left and `.cell-bar` to compare values within a column.
- Compact workspace headers wrap actions together when the title needs more room. Page tabs share the header background, and compact metric strips use larger values on wide screens.

### Skill and checks

- The layout guide starts with the reader's task and covers reports, data views, workspaces, forms and embeds. The [sample report](catalog/interfaces/report.html) shows how the pieces fit together.
- `compose.py` accepts an omitted or empty `SUMMARY` in `page-head` and `SECTION_SUMMARY` in `section`. Both cases leave out the paragraph.
- Browser tests check column alignment, table scrolling and header wrapping at 1440, 640 and 320 px. Visual tests now cover the report on desktop and mobile.

## 1.2.0

### Skill

- `compose.py --list-placeholders` covers the seven layouts with no fragment and names the catalog example to copy. `authoring.md` lists them.
- A slide key made only of digits is rejected, because `#12` opens page twelve.
- A heading owns the gap under it. `references/interfaces/layout.md` says so, and the page check fails a heading that sits on the block below.

### Slides

- The sample decks are about Craft slides: `case-study` shows how a deck gets built, `delivery-demo` how one deck is presented, shared, printed and checked. The site and the README list catalogs and showcases as separate groups.
- Clicking video controls, a label or a summary no longer advances the slide.
- Counters drop their fixed size after counting, so numbers reflow after a resize or full screen.
- Grid and strip overviews open about 30 times faster on long decks: off-screen tiles skip layout.
- Line splitting and counters read every size first and write after, so a step costs 2 layouts instead of up to 9.
- Bar, column and wipe reveals animate transforms instead of width, height and left. Stacked columns still animate height.
- Images in the catalogs and the `MEDIA` example load lazily from the markup. The late runtime fallback is gone.
- New decks no longer ship highlight.js. The `code` fragment adds it, and `compose.py` puts dependency scripts before `deck.js`.
- `code-source.js` is gone: no deck loaded it.
- A step in a long deck updates only the page that closes and the page that opens, and video prewarming looks only at pages near the open one.

### Checks and tooling

- `compose.py` and `scaffold.py` fill placeholders in one pass, so a value that contains a placeholder name in double braces stays text.
- `check_project.py` checks `url()` in `<style>` blocks, ignores videos inside comments, finds `.qr` with any attribute order, reads counters the way `deck.js` does for the deck language, and requires a pinned version on CDN URLs. The version must sit on the package or repository segment (`pkg@1.2.3`, `gh/user/repo@sha`, each item of a jsDelivr `/combine/`), and `preconnect` links are skipped. The rule lives in `craft.json`, and the deck probe applies the same one to runtime requests.
- The page check no longer writes a file next to your page, and it catches low contrast in `oklch()` and `color-mix()` colors.
- `deck_map.py` counts `<img class="frag">` and other void reveal steps, so its page numbers match the deck.
- `deck_probe.mjs` exits non-zero when a deck fails, waits on conditions instead of fixed sleeps, and accepts slow clips such as `data-playback-rate="0.25"`.
- Chromium starts when `TMPDIR` is long, reports why it failed, is found in macOS and Windows install folders, and leaves no profile behind. The viewports and the Chromium names live once in `craft.json`.
- `make check` runs in under a second instead of 3.6 s. `check_project.py --full` on the catalog deck takes 15 s instead of 29 s, `make test` about 19 s instead of 31 s. The tests share one Chromium.
- `build.py`, `pages.py` and `release.py` refuse to delete the checkout or a folder they did not create. `release.py --name` takes one folder name only.
- `craft-complete.zip` includes `bundle.py`. Archives are byte-identical across operating systems and checkout line endings (`.gitattributes` keeps LF), and CI checks the tag against `craft.json` and tests the archives before publishing.
- `bundle.py` parses HTML. It keeps page links, `defer` and `type="module"`, drops fonts the page never uses (character references count as text), strips CSS comments in linked and inline styles, and stops with a clear message on a missing asset. With highlight.js out of the starter, a bundled starter deck shrinks from 387 KB to 194 KB.
- CI runs its browser stages as parallel jobs, and the visual comparison reuses that run's renders.
- The CSS audit counts a class as documented only where the docs write it as a class, not where the same word appears in prose.
- `make test-release` takes about 7 s instead of 13 s: it shares one browser and runs the catalog checks in the background.
- Every review shot names its theme and deck shots use static motion, so a render no longer depends on the system color scheme or on where the cover lanes have drifted. The visual comparison passes locally again.

## 1.1.1

### Skill

- A `statement` slide holds only the claim. The fragment lost its `QUALIFIER` slot, the catalog claims lost their notes, and the talk outline says not to add a caption, number or source under a claim.
- Small text under the main text is off by default. `SOURCE` on `figure`, `table` and `chart` and `FINDING` on `code` are optional notes: left out, they leave no empty element. The selection rules say when a note is worth it.
- The comparison rules no longer ask for neutral columns. The right side keeps the template's accent fill as the second state or the result, and options with no order go into a table.
- A change of state shows as motion from the old state to the new one, drawn by the subject's own code. The motion reference has a section on it.
- Plan chapters sit on one level of abstraction. A plan item is a topic, not a finding or a detail of one chapter.
- A subject that already has its own markup goes on the slide as that markup, not redrawn and not as screenshots. Each state is a reveal step, and on a forward step the values run to the new state through the original drawing code. No embedded site, buttons or manual scroll.

### Slides

- With a mouse, the button that shows the controls is back in the bottom right corner, where the panel's close button is.
- A touch screen has no such button and nothing covers the page number. A tap works as in a reader app: the left third goes back, the right third forward, the middle shows or hides the panel.
- The `list` fragment takes `LIST_STYLE`: `bullets` with a number column for a spoken order, or `plain-list` with a circle for equal points. A point's title is a `<strong>`, so a plan right after the cover no longer skips a heading level. An `h3` title still works. A `plain-list` point with a title and a note keeps the circle on the title's first line.
- A `figure` with a contained image sizes its media column from the image. A narrow image no longer leaves a wide gap before the text. Wide images keep the old share.
- The chapter curtain is gone. Moving to or from a divider no longer sweeps an accent fill across the screen, and the next slide starts its motion right away.

### Checks and tooling

- A placeholder of kind `note` is optional in `compose.py`. A placeholder can also list its allowed values, and `compose.py` rejects any other.
- A `.bullets` item without `data-n` fails the check, since it leaves an empty number column. Items of a list nested in a point are not counted.

## 1.1.0

### Skill

- `scaffold.py --lang ru` writes Russian labels for the deck controls and the theme toggle. They come from `assets/shared/locales/ru.json`, so a Russian deck no longer ships with English buttons.
- The slide reading route is split. `slides-talk` covers how a talk is built, and the new `slides-data` route adds charts, motion, media and code. `slides-talk` had grown to 31,998 of its 32,000 characters.
- `references/slides/motion.md` gives curves and timings for motion a deck adds in its own CSS: lines, paths and shapes drawn on a step. Adapted from the Stageshow skill by Benji Taylor (MIT).
- The shell reference says where a document's `h1` goes. The notice reference lists its four modifiers. An interface gets one accent fill per screen. Russian material uses Russian headings, labels and tags.

### Tokens

- The accent fill is darker: `#b02b37` instead of `#c5303d`. Quiet white text on it goes from 3.86:1 to 4.5:1, and plain white from 5.43:1 to 6.47:1. Hover fills move by the same amount.

### Slides

- `.flow-branch` splits a flow step into two parallel nodes that join at the next step. The catalog has a "Fork and join" example.
- A long code line wraps instead of running off the slide. The rest of the line continues 2ch deeper than the line's own indent. A `.code-run` keeps each command on one line.
- The pointer hides after 2.5 s without movement and comes back on the next move. The grid and strip overviews keep it.
- `data-frag="after-count"` shows a note once the counters on the slide have stopped.
- Images on screenshot, figure and photo slides appear at their final size, without the zoom.
- On slides wider than 1600 px, diagram lines stay one whole pixel and match the box borders.
- A no-break space in a heading no longer splits a line, so short Russian words stay with the next word.

### Interface

- A code block inside `.prose` no longer draws a second frame.

### Checks and tooling

- `check_project.py --only key1,key2` walks only those slides. On a 75-page deck, two slides take about 3 s instead of 24.
- A deck with `data-target="desktop"` on `.deck` is checked at 1440 px only, without the phone pass.
- Contrast checks: theme role pairs in both themes, text on panels, and every text line against the frame behind it, so text over pictures and gradients is covered. Below 4.5:1 (3:1 for large text) fails.
- The overlap check now covers the whole page, not only the first screen. A lower heading larger than the `h1` fails.
- The static check fails on catalog markup copied into a project and on Craft modifiers no stylesheet defines, such as `notice--warning`.
- `bundle.py` inlines local `img src` and stops on a local `srcset` or `poster` instead of writing a broken picture.
- `release.py` trusts the written PDF over Chromium's exit code, which is non-zero on macOS teardown.

Ivan Lutsenko contributed the reading route split, the pointer, the motion rules, `.flow-branch`, `data-target` and the first version of code wrapping.

## 1.0.0

The first release.

### Skill

- Craft is in English: the skill, references, catalogs, script messages and comments. `scaffold.py` creates projects with `lang="en"` by default. `references/russian.md` covers Russian material: fixed slide words, control labels, numbers and typography.
- References are split by topic, one file per component, and `SKILL.md` routes to them by what the material contains. `check.py` limits each reading route to 32,000 characters and each file to 6,500.
- `references/slides/narrative.md` describes how a talk is built: cover, plan, numbered chapters, episodes, takeaways and the end slide.
- `scaffold.py --author` starts a talk with an author, and the `cover` fragment opens it.

### Slides

- The end slide puts the author bottom left and the contact as a QR code bottom right.
- Motion where a step adds something: diagram arrows draw toward their node, the time axis reaches a new event, step rules and statement underlines draw, big headings and quotes rise line by line, a chapter change passes through an accent curtain, and lanes on the cover and dividers drift.
- The title over full-slide media sits top left and leaves after three seconds; `.s-shot--title-center` hangs it in the middle.
- A screen recording uses the `screenshot` layout like an image.
- `deck.js` and `theme.js` read their labels from data attributes, so a deck or page in another language can override them.

### Interface

- Hover recolors labels only. Frames stay neutral.
- Tab strips and section navigation have no fill of their own and no numbers. They take the color of the container they sit in.
- A compact workspace header without a lede is a single bar, on a phone too.
- The selected segment fills to its edges.
- A `.scroll-region` hands the wheel to the page when it has nothing to scroll.
- The templates catalog page draws each template's geometry on a wide screen and a phone.

### Checks and tooling

- `check_project.py` has three levels: `--static-only`, a default render pass for every edit, and `--full` before handoff.
- `release.py --check static|render|full` (default `full`) picks how far a release is checked.
- One Chromium session per check. The deck probe runs named passes and plays motion ten times faster.
- `make check`, `smoke`, `test` (parallel) and `visual-test` are the stages. A full local cycle takes about a minute.
- The catalogs are published on GitHub Pages with a documentation home page. A `v*` tag makes CI publish the archives as a GitHub release.
