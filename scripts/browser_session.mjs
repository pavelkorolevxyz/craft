#!/usr/bin/env node
// One Chromium for a whole test run. Reads JSON requests line by line on
// stdin and answers each with one JSON line on stdout. A request may carry
// an "id"; the answer repeats it. Up to four requests run at once, each in
// a fresh browser context, so answers can come back out of order.
//
//   {"op": "dump", "url": "file:///…", "width": 1440, "height": 900, "title": "original title"}
//     → {"html": "<html>…"} once the page has set a new document.title (or after 5 s)
//   {"op": "pdf", "url": "file:///…", "width": 1280, "height": 720, "path": "/tmp/out.pdf"}
//     → {"bytes": 12345}
//   {"op": "shot", "url": "file:///…", "width": 1440, "height": 900, "path": "/tmp/out.png"}
//     → {"bytes": 12345} once fonts, images and two frames have settled
//   {"op": "endpoint"}
//     → {"endpoint": "ws://…"} for child processes: with CRAFT_CDP_ENDPOINT
//       set to it, cdp.mjs opens pages in this browser instead of starting one
//
// It replaces a cold `chromium --dump-dom` or `--print-to-pdf` start per call.
import { writeFile } from 'node:fs/promises';
import { createInterface } from 'node:readline';
import { launchBrowser } from './cdp.mjs';

const PARALLEL = 4;
const browser = await launchBrowser();
let visit = 0;

async function open(url, width, height) {
  const page = await browser.newPage();
  await page.viewport(width, height);
  visit += 1;
  // A unique query makes the browser load the file again.
  const [address, anchor] = url.split('#');
  const fresh = `${address}${address.includes('?') ? '&' : '?'}session=${visit}${anchor !== undefined ? `#${anchor}` : ''}`;
  await page.navigate(fresh);
  return page;
}

async function handle(request) {
  if (request.op === 'endpoint') return { endpoint: browser.endpoint };
  if (!['dump', 'pdf', 'shot'].includes(request.op)) throw Error(`unknown op ${request.op}`);
  const page = await open(request.url, request.width, request.height);
  try {
    if (request.op === 'dump') {
      await page.until(`document.title !== ${JSON.stringify(request.title ?? '')}`, { timeout: 5000 });
      return { html: await page.evaluate('document.documentElement.outerHTML') };
    }
    if (request.op === 'pdf') {
      const pdf = await page.send('Page.printToPDF', {}, 180000);
      const data = Buffer.from(pdf.data, 'base64');
      await writeFile(request.path, data);
      return { bytes: data.length };
    }
    await page.evaluate(`Promise.all([...document.images].map((image) => image.decode().catch(() => null)))
      .then(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
      .then(() => true)`);
    const shot = await page.send('Page.captureScreenshot', { format: 'png' });
    const data = Buffer.from(shot.data, 'base64');
    await writeFile(request.path, data);
    return { bytes: data.length };
  } finally {
    await page.close();
  }
}

let running = 0;
const queue = [];
const answer = (request, body) => process.stdout.write(JSON.stringify(request?.id === undefined ? body : { id: request.id, ...body }) + '\n');
const pump = () => {
  while (running < PARALLEL && queue.length) {
    const request = queue.shift();
    running += 1;
    handle(request)
      .then((body) => answer(request, body), (failure) => answer(request, { error: failure.message }))
      .finally(() => { running -= 1; pump(); });
  }
};

const lines = createInterface({ input: process.stdin });
for await (const line of lines) {
  if (!line.trim()) continue;
  let request;
  try {
    request = JSON.parse(line);
  } catch (failure) {
    answer(null, { error: failure.message });
    continue;
  }
  queue.push(request);
  pump();
}
while (running || queue.length) await new Promise((resolve) => setTimeout(resolve, 20));
await browser.close();
