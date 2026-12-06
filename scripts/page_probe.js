// In-browser page check. The runner in check_project.py calls craftProbe
// for each test viewport and passes the result back to Python as JSON.
// The visual checks look for what a reader would see: overlapping and overflowing text,
// low contrast, small type and small tap targets.
//
// parseColor comes from PAGE_COLOR in contrast.mjs. page_check.mjs puts it in
// front of this file, so both probes read colors the same way.

// The smallest gap between a heading's text and the block under it, in heading font sizes.
const HEADING_GAP = 0.1;

function craftProbe(frame, surface) {
  const win = frame.contentWindow;
  const document = frame.contentDocument;
  const root = document.documentElement;
  // Layout and theme stay put between the theme switches below, so element
  // boxes and computed styles are read once per element. clearCaches runs
  // after every switch. Boxes are taken at the top scroll position; the
  // overlap pass scrolls and reads its own fresh boxes.
  let styles = new Map();
  let boxes = new Map();
  const clearCaches = () => { styles = new Map(); boxes = new Map(); };
  const styleOf = (el) => {
    let style = styles.get(el);
    if (!style) { style = win.getComputedStyle(el); styles.set(el, style); }
    return style;
  };
  const rectOf = (el) => {
    let rect = boxes.get(el);
    if (!rect) { rect = el.getBoundingClientRect(); boxes.set(el, rect); }
    return rect;
  };
  const innerWidth = win.innerWidth;
  const sample = (list) => list.slice(0, 3).map(describe);

  function describe(el) {
    let name = el.tagName.toLowerCase();
    if (el.id) name += `#${el.id}`;
    if (typeof el.className === "string" && el.className.trim()) name += "." + el.className.trim().split(/\s+/).slice(0, 2).join(".");
    const text = (el.textContent || "").trim().replace(/\s+/g, " ").slice(0, 32);
    return text ? `${name} "${text}"` : name;
  }

  function toggleTheme() {
    const before = root.dataset.theme;
    const button = document.querySelector("[data-theme-toggle]");
    if (surface === "slides") document.dispatchEvent(new win.KeyboardEvent("keydown", { key: "T" }));
    else if (button) button.click();
    clearCaches();
    return before !== root.dataset.theme;
  }

  // Color transitions would still return the old value right after a theme switch.
  const still = document.createElement("style");
  still.textContent = "*,*::before,*::after{transition:none!important;animation:none!important}";
  document.head.append(still);
  const changed = toggleTheme();
  const controls = [...document.querySelectorAll("button,input,select,textarea,a[href]")];
  const unnamed = controls.filter((el) => {
    const label = el.closest("label") || (el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`));
    return !(el.getAttribute("aria-label") || el.getAttribute("title") || el.textContent.trim() || label);
  }).length;
  const ranks = [...document.querySelectorAll("h1,h2,h3,h4,h5,h6")].map((el) => Number(el.tagName[1]));
  const jumps = ranks.slice(1).filter((rank, i) => rank > ranks[i] + 1).length;
  const slides = [...document.querySelectorAll(".slide")];
  const panel = document.querySelector(".help-panel");
  let spill = 0;
  if (panel) {
    const hidden = panel.hidden;
    panel.hidden = false;
    spill = Math.max(0, ...[...panel.querySelectorAll("button,label")].map((el) => Math.ceil(el.getBoundingClientRect().right - innerWidth)));
    panel.hidden = hidden;
  }

  const result = {
    scroll: root.scrollWidth,
    viewport: innerWidth,
    unnamed,
    jumps,
    themeChanged: changed,
    slides: slides.length,
    undeclared: slides.filter((el) => !el.dataset.slideLayout).length,
    active: document.querySelectorAll(".slide[data-active]").length,
    spill,
    shell: Boolean(document.querySelector("[data-craft-shell]")),
  };
  if (surface !== "interface") return result;

  const visible = (el) => el.checkVisibility({ contentVisibilityAuto: true, opacityProperty: true, visibilityProperty: true })
    && rectOf(el).width > 0 && !el.closest(".sr-only,.icon-sprite,svg");
  const elements = [...document.body.querySelectorAll("*")].filter(visible);

  const bordered = elements.filter((el) => rectOf(el).width > 8 && !el.closest("table"));
  const owns = (el, side) => parseFloat(styleOf(el)[`border${side}Width`]) > 0 && styleOf(el)[`border${side}Style`] !== "none";
  // Top borders sorted by their top edge, so each bottom border looks only
  // at the tops within 0.75 px of it instead of at every top on the page.
  const tops = bordered.filter((el) => owns(el, "Top")).map((el) => [el, rectOf(el)]).sort((a, b) => a[1].top - b[1].top);
  const firstTop = (y) => {
    let low = 0;
    let high = tops.length;
    while (low < high) { const mid = (low + high) >> 1; if (tops[mid][1].top < y) low = mid + 1; else high = mid; }
    return low;
  };
  const doubleBorders = bordered.filter((el) => owns(el, "Bottom")).filter((a) => {
    const ar = rectOf(a);
    for (let i = firstTop(ar.bottom - 0.75); i < tops.length && tops[i][1].top <= ar.bottom + 0.75; i += 1) {
      const [b, br] = tops[i];
      if (a === b) continue;
      const overlap = Math.min(ar.right, br.right) - Math.max(ar.left, br.left);
      if (overlap > 8 && overlap >= Math.min(ar.width, br.width) * 0.8) return true;
    }
    return false;
  });
  const pageTabs = [
    ...document.querySelectorAll(".workspace-head + .tabs:not(.tabs--page)"),
    // The section bar spans the full width of the header above it. Without
    // a header in front of it, the window width is the measure.
    ...[...document.querySelectorAll(".tabs--page > .tablist")].filter((el) => {
      const r = rectOf(el);
      const head = el.parentElement.previousElementSibling;
      const frame = head?.matches(".workspace-head") ? rectOf(head) : { left: 0, right: root.clientWidth };
      return Math.abs(r.left - frame.left) > 0.5 || Math.abs(r.right - frame.right) > 0.5;
    }),
  ];

  // Text means an own text node outside code blocks and scrollable tables.
  // Inline code stays in: a long path in a narrow column runs over its neighbor.
  const textRect = (el) => {
    const range = document.createRange();
    range.selectNodeContents(el);
    return range.getBoundingClientRect();
  };
  const texts = elements.filter((el) => [...el.childNodes].some((node) => node.nodeType === 3 && node.textContent.trim()));
  const prose = texts.filter((el) => !el.closest("pre,.table-scroll,.scroll-region,input,select,textarea"));

  const outside = prose.filter((el) => {
    const s = styleOf(el);
    if (s.overflowX !== "visible") return false;
    const t = textRect(el);
    const box = rectOf(el);
    return t.width > 0 && (t.right > box.right + 2 || t.left < box.left - 2);
  });
  const clipped = prose.filter((el) => {
    const s = styleOf(el);
    return ["hidden", "clip"].includes(s.overflowX) && s.textOverflow !== "ellipsis" && el.scrollWidth > el.clientWidth + 1;
  });
  const tiny = texts.filter((el) => parseFloat(styleOf(el).fontSize) < 11.5);

  // The page title is the h1. A larger h2 means the real title was demoted to
  // get past the one-h1 rule while the header bar kept the h1.
  const title = [...document.querySelectorAll("h1")].find(visible);
  const titleSize = title ? parseFloat(styleOf(title).fontSize) : Infinity;
  const headingScale = [...document.querySelectorAll("h2,h3,h4,h5,h6")].filter(visible).filter((el) => parseFloat(styleOf(el).fontSize) > titleSize + 0.5);

  // A heading belongs to the content under it, so it needs a visible gap there.
  // Without one it reads as part of that block. This happens when a broader
  // selector, such as "main ul { margin: 0 }", overrides the block's own margin.
  const stuck = [...document.querySelectorAll("h1,h2,h3,h4,h5,h6")].filter(visible).filter((heading) => {
    let next = heading.nextElementSibling;
    while (next && !visible(next)) next = next.nextElementSibling;
    if (!next) return false;
    const text = textRect(heading);
    const box = rectOf(next);
    if (box.top < text.bottom - 1 || Math.min(text.right, box.right) - Math.max(text.left, box.left) < 8) return false;
    return box.top - text.bottom < parseFloat(styleOf(heading).fontSize) * HEADING_GAP;
  });

  const pinnedMemo = new Map();
  const pinned = (el) => {
    if (!el) return false;
    if (!pinnedMemo.has(el)) pinnedMemo.set(el, ["fixed", "sticky"].includes(styleOf(el).position) || pinned(el.parentElement));
    return pinnedMemo.get(el);
  };
  const placed = prose.filter((el) => !pinned(el)).map((el) => [el, textRect(el)]).filter(([, r]) => r.width > 2 && r.height > 2);
  const overlaps = [];
  for (let i = 0; i < placed.length && overlaps.length < 10; i += 1) {
    for (let j = i + 1; j < placed.length; j += 1) {
      const [a, ra] = placed[i];
      const [b, rb] = placed[j];
      if (a.contains(b) || b.contains(a)) continue;
      const x = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left);
      const y = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top);
      if (x <= 3 || y <= 3) continue;
      // Hit testing sees only the viewport, so scroll the point on screen first.
      // The theme scrolls smoothly, so ask for an instant jump or nothing moves yet.
      const cy = (Math.max(ra.top, rb.top) + Math.min(ra.bottom, rb.bottom)) / 2 + win.scrollY;
      win.scrollTo({ top: Math.max(0, cy - win.innerHeight / 2), behavior: "instant" });
      const na = textRect(a);
      const nb = textRect(b);
      const hits = document.elementsFromPoint((Math.max(na.left, nb.left) + Math.min(na.right, nb.right)) / 2, (Math.max(na.top, nb.top) + Math.min(na.bottom, nb.bottom)) / 2);
      if (hits.some((h) => a.contains(h)) && hits.some((h) => b.contains(h))) overlaps.push(a);
    }
  }
  win.scrollTo({ top: 0, behavior: "instant" });

  // Any CSS color: rgb, oklch, color-mix and the rest go through a canvas.
  const parse = parseColor;
  // A color inside a gradient: a function with one level of nesting, such
  // as color-mix(in oklch, oklch(...) 25%, ...), a hex value or a keyword.
  const COLOR = String.raw`(?:[a-z-]+\((?:[^()]|\([^()]*\))*\)|#[0-9a-f]+|[a-z]+)`;
  const SOLID_GRADIENT = new RegExp(`linear-gradient\\((${COLOR}),\\s*(${COLOR})\\)`, "gi");
  const blend = (top, bottom) => ({
    r: top.r * top.a + bottom.r * (1 - top.a),
    g: top.g * top.a + bottom.g * (1 - top.a),
    b: top.b * top.a + bottom.b * (1 - top.a),
    a: 1,
  });
  const luminance = ({ r, g, b }) => {
    const channel = (v) => { const c = v / 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
  };
  // Backdrop from top to bottom. For each ancestor, solid gradients come first in
  // declaration order, then the background color. Collection stops at the first opaque color.
  // Each element's own layers are read once per theme. The ancestor walk
  // then costs no style reads for the elements that share a parent.
  let ownLayers = new Map();
  const layersOf = (p) => {
    if (!ownLayers.has(p)) {
      const s = styleOf(p);
      const layers = [];
      let image = false;
      let opaque = false;
      if (s.backgroundImage.includes("url(")) image = true;
      else {
        for (const m of s.backgroundImage.matchAll(SOLID_GRADIENT)) {
          if (m[1] === m[2]) layers.push(parse(m[1]));
        }
        const color = parse(s.backgroundColor);
        if (color && color.a > 0) layers.push(color);
        opaque = Boolean(color && color.a >= 1);
      }
      ownLayers.set(p, { image, opaque, layers: layers.filter(Boolean) });
    }
    return ownLayers.get(p);
  };
  const backdrop = (el) => {
    const layers = [];
    for (let p = el; p; p = p.parentElement) {
      const own = layersOf(p);
      if (own.image) return null;
      layers.push(...own.layers);
      if (own.opaque) break;
    }
    let base = { r: 255, g: 255, b: 255, a: 1 };
    for (const layer of layers.reverse()) base = blend(layer, base);
    return base;
  };
  const disabled = (el) => Boolean(el.closest(":disabled,[aria-disabled=true],fieldset:disabled")) || Boolean(el.closest("label")?.querySelector(":disabled"));
  const lowContrast = (theme) => prose.filter((el) => !disabled(el)).filter((el) => {
    const s = styleOf(el);
    const fg = parse(s.color);
    const bg = backdrop(el);
    if (!fg || !bg) return false;
    const text = blend(fg, bg);
    const l1 = luminance(text);
    const l2 = luminance(bg);
    const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    const size = parseFloat(s.fontSize);
    const large = size >= 24 || (size >= 18.66 && Number(s.fontWeight) >= 700);
    return ratio < (large ? 3 : 4.5) - 0.01;
  }).map((el) => `${theme}: ${describe(el)}`);
  const contrast = lowContrast(root.dataset.theme);
  // Second theme: through the toggle when there is a shell, otherwise through the attribute.
  const before = root.dataset.theme;
  if (!toggleTheme()) root.dataset.theme = before === "light" ? "dark" : "light";
  clearCaches();
  ownLayers = new Map();
  contrast.push(...lowContrast(root.dataset.theme));

  const inSentence = (el) => el.matches("a") && [...el.parentElement.childNodes].some((node) => node.nodeType === 3 && node.textContent.trim());
  const smallTargets = elements.filter((el) => el.matches("button,a[href],input:not([type=hidden]),select,textarea,summary,[role=tab]") && !inSentence(el)).filter((el) => {
    const own = rectOf(el);
    const labelEl = el.closest("label");
    const label = labelEl ? rectOf(labelEl) : own;
    return Math.max(own.height, label.height) < 24 || Math.max(own.width, label.width) < 24;
  });

  return Object.assign(result, {
    doubleBorders: sample(doubleBorders), doubleBordersCount: doubleBorders.length,
    pageTabs: sample(pageTabs), pageTabsCount: pageTabs.length,
    overlaps: sample(overlaps), overlapsCount: overlaps.length,
    outside: sample(outside), outsideCount: outside.length,
    clipped: sample(clipped), clippedCount: clipped.length,
    tiny: sample(tiny), tinyCount: tiny.length,
    headingScale: sample(headingScale), headingScaleCount: headingScale.length,
    stuck: sample(stuck), stuckCount: stuck.length,
    contrast: contrast.slice(0, 3), contrastCount: contrast.length,
    smallTargets: sample(smallTargets), smallTargetsCount: smallTargets.length,
  });
}
