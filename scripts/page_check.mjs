#!/usr/bin/env node
// Browser check of standalone Craft pages in one Chromium session.
//
//   node scripts/page_check.mjs page/index.html [more/index.html] [--surface interface|slides] [--viewports 1440x900,390x844] [--pdf]
//
// For each page it loads the three test viewports at once in iframes, runs
// page_probe.js in each (layout, theme, accessibility and visual checks),
// and with --pdf prints the page to measure the PDF. Prints a JSON array:
// [{ index, viewports: [...], pdfBytes }]. deck_probe.mjs reuses
// probeViewports for its own viewports pass.
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { VIEWPORTS, launch, shortTempBase } from './cdp.mjs';
import { PAGE_COLOR } from './contrast.mjs';

export { VIEWPORTS };

const here = path.dirname(fileURLToPath(import.meta.url));

function harness(probe, address, surface, viewports) {
  const initialized = surface === 'interface'
    ? "const toggle=document.querySelector('[data-theme-toggle]');return !toggle||Boolean(toggle.getAttribute('aria-label'));"
    : "return document.querySelectorAll('.slide[data-active]').length===1;";
  return `<!doctype html>
<html><head><meta charset="utf-8"><title>craft-check:pending</title>
<style>iframe { position: absolute; inset: 0 auto auto 0; border: 0; }</style></head>
<body><script>
${probe}
const frames = ${JSON.stringify(viewports)}.map(([width, height]) => {
  const frame = document.createElement('iframe');
  frame.width = width;
  frame.height = height;
  frame.src = ${JSON.stringify(address)};
  document.body.append(frame);
  return frame;
});
// An exception in the probe ends the wait at once with its message,
// instead of leaving the caller to poll until its timeout.
const fail = (failure) => { window.craftCheck = { error: String(failure && failure.stack || failure) }; };
const inspectWhenReady = () => {
  try {
    const loaded = frames.every(frame => {
      const document = frame.contentDocument;
      if (!document || frame.contentWindow.location.href === 'about:blank' || document.readyState !== 'complete') return false;
      ${initialized}
    });
    if (!loaded) { setTimeout(inspectWhenReady, 10); return; }
    Promise.all(frames.map(frame => frame.contentDocument.fonts.ready)).then(() => {
      window.craftCheck = frames.map(frame => craftProbe(frame, ${JSON.stringify(surface)}));
    }).catch(fail);
  } catch (failure) {
    fail(failure);
  }
};
inspectWhenReady();
</script></body></html>`;
}

// Loads the page in every viewport at once and returns the page_probe results.
export async function probeViewports(page, index, surface, viewports = VIEWPORTS) {
  const probe = PAGE_COLOR + '\n' + await readFile(path.join(here, 'page_probe.js'), 'utf8');
  // The harness lives in a folder of its own, so it never replaces a file of
  // the project and parallel checks of one page do not collide. Chromium runs
  // with --allow-file-access-from-files, so the frames stay readable from there.
  const folder = await mkdtemp(path.join(shortTempBase(), 'craft-check-'));
  const file = path.join(folder, 'check.html');
  await writeFile(file, harness(probe, `${pathToFileURL(index).href}?visit=${Date.now()}`, surface, viewports), { flag: 'wx' });
  try {
    await page.viewport(1500, 1000);
    await page.navigate(pathToFileURL(file).href);
    // A slow runner may need a while for three iframes of a long page.
    const results = await page.until('window.craftCheck', { timeout: 60000 });
    if (!results) throw Error('the page check did not finish in 60 s');
    if (results.error) throw Error(`the page check failed in the page: ${results.error}`);
    return results;
  } finally {
    await rm(folder, { recursive: true, force: true });
  }
}

export async function printBytes(page, index) {
  await page.viewport(1280, 720);
  await page.navigate(`${pathToFileURL(index).href}?print=${Date.now()}`);
  const pdf = await page.send('Page.printToPDF', { printBackground: true }, 120000);
  return Buffer.from(pdf.data, 'base64').length;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2);
  const option = (name) => {
    const at = args.indexOf(name);
    return at >= 0 ? args[at + 1] : null;
  };
  const surface = option('--surface') || 'interface';
  const viewports = option('--viewports') ? option('--viewports').split(',').map((item) => item.split('x').map(Number)) : VIEWPORTS;
  const valued = new Set(['--surface', '--viewports']);
  const indexes = args.filter((value, position) => !value.startsWith('--') && !valued.has(args[position - 1])).map((value) => path.resolve(value));
  const page = await launch();
  const output = [];
  try {
    for (const index of indexes) {
      const viewportsResult = await probeViewports(page, index, surface, viewports);
      const pdfBytes = args.includes('--pdf') ? await printBytes(page, index) : null;
      output.push({ index, viewports: viewportsResult, pdfBytes });
    }
  } finally {
    await page.close();
  }
  process.stdout.write(JSON.stringify(output) + '\n');
}
