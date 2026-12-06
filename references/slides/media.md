# Video and images

## Video

A recording uses `screenshot` like an image: `<video class="media-cover">` in `.shot`. If the top left title covers what matters, use `.s-shot--title-center`.

`media.js` loads after `deck.js` and runs every video. `data-media` sets the role:

| Role | Behavior |
|---|---|
| `demo` (default) | Restarts on entering the slide, keeps its position across its reveals |
| `scene` | Shared scene background: pages with the same `data-scene` continue one position |
| `manual` | Does not start on its own, keeps `controls` |

Options: `loop`, `data-playback-rate`, `data-rewind` (back to the start after the end), `data-sound`. Only the open page's video plays; a blocked one retries on the next gesture. Every video needs a `poster` and `preload="none"`.

Preload radius on `.deck`: `data-prewarm-images` (3 pages), `data-prewarm-videos` (1), `data-release-videos` (4, then a video is released).

## A demo from existing markup

If the subject has its own markup, such as a page, a component, an SVG or a renderer, reuse it on the slide. Do not redraw it from scratch or replace it with screenshots.

- Copy the original HTML, CSS, SVG, scripts and data the demo needs into a deck folder like `live/<name>/`. Change only what the deck needs: drop the controls, put theme values in, keep ids from repeating on every page copy. It must work over `file://` with no network.
- Each state is a reveal step. `.frag` items carry the state's data, a local script listens for `craft-slidechange` and draws the last shown state. The final frame and the PDF show the last state.
- On a forward step, run the values from the previous state to the next through the original drawing code, see [state changes](motion.md). With motion off the new state shows at once.
- No buttons, sliders, manual scroll or embedded site. Do not put the original page in an `<iframe>`.

## Images and cropping

An image starts at the left edge of the text area. A frame with `.media-contain` takes the image's aspect ratio. Mark a photo crop with `data-crop` on the container. Mark a window where text is meant to show only partly with `data-clip="intended"`. Without a mark, the check treats cropping as an error.
