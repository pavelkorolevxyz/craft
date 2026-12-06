// Minimal Chrome DevTools Protocol client with no npm packages.
// Needs Node.js with built-in WebSocket (22+) and Chromium.
import { spawn } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { homedir, tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const BROWSER = JSON.parse(readFileSync(path.join(path.dirname(fileURLToPath(import.meta.url)), 'craft.json'), 'utf8')).browser;
// The test viewports of every page check. craft.json keeps them for Python and Node alike.
export const VIEWPORTS = BROWSER.viewports;

// CHROMIUM wins. Then the names in craft.json on PATH, then the macOS and
// Windows install paths. lib.py walks the same list in the same order.
export function findChromium() {
  if (process.env.CHROMIUM) return process.env.CHROMIUM;
  const dirs = (process.env.PATH || '').split(path.delimiter).filter(Boolean);
  const suffixes = process.platform === 'win32' ? ['.exe', ''] : [''];
  for (const candidate of BROWSER.chromium) {
    if (!candidate.includes('/')) {
      for (const dir of dirs) {
        for (const suffix of suffixes) {
          const found = path.join(dir, candidate + suffix);
          if (existsSync(found)) return found;
        }
      }
      continue;
    }
    let missing = false;
    const expanded = candidate
      .replace(/^~(?=\/)/, homedir())
      .replace(/\$\{([^}]+)\}/g, (_, name) => process.env[name] ?? (missing = true, ''));
    if (!missing && existsSync(expanded)) return path.normalize(expanded);
  }
  throw Error('Chromium is required. If it is not on PATH, set CHROMIUM=/path/to/browser.');
}

// Chromium puts its singleton Unix socket under TMPDIR, and a socket path
// has a limit of about 104 bytes. A long TMPDIR, such as the per-user one on
// macOS or in a sandbox, makes Chromium abort at start with SIGABRT, so the
// profile and Chromium's own TMPDIR move to /tmp then.
export function shortTempBase() {
  const base = tmpdir();
  if (process.platform === 'win32' || base.length <= 40 || !existsSync('/tmp')) return base;
  return '/tmp';
}

// Starts Chromium and returns { endpoint, newPage, close }.
export async function launchBrowser({ width = 1280, height = 720 } = {}) {
  const base = shortTempBase();
  const profile = await mkdtemp(path.join(base, 'craft-cdp-'));
  let browser;
  let stderr = '';
  let exited = null;
  try {
    const binary = findChromium();
    browser = spawn(binary, [
      '--headless=new', '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage',
      '--hide-scrollbars', '--mute-audio', '--autoplay-policy=no-user-gesture-required',
      '--allow-file-access-from-files', '--no-first-run', '--no-default-browser-check',
      `--window-size=${width},${height}`,
      '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank',
    ], { stdio: ['ignore', 'ignore', 'pipe'], env: { ...process.env, TMPDIR: base } });
    // Chromium writes to stderr for its whole life. The pipe is read to the
    // end so it never fills, and only the tail is kept for an error message.
    browser.stderr.setEncoding('utf8');
    browser.stderr.on('data', (chunk) => { stderr = (stderr + chunk).slice(-4000); });
    browser.once('error', (failure) => { exited = failure.message; });
    browser.once('exit', (code, signal) => { exited = signal ? `signal ${signal}` : `code ${code}`; });

    let port;
    for (let attempt = 0; attempt < 400 && !port && !exited; attempt += 1) {
      try {
        port = Number((await readFile(path.join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0]);
      } catch {
        await sleep(25);
      }
    }
    if (!port) {
      const reason = exited ? `Chromium exited at start (${exited})` : 'Chromium did not open the debugging port in 10 s';
      const tail = stderr.trim() ? `\n${stderr.trim().split('\n').slice(-12).join('\n')}` : '';
      throw Error(`${reason}: ${binary}${tail}`);
    }
    const { webSocketDebuggerUrl } = await (await fetch(`http://127.0.0.1:${port}/json/version`)).json();
    const connection = await connectBrowser(webSocketDebuggerUrl);
    return {
      ...connection,
      close: async () => {
        await connection.close();
        if (browser.exitCode === null && browser.signalCode === null) {
          browser.kill('SIGTERM');
          // The fallback timer is cleared on exit, or it would keep Node alive for 3 s.
          await new Promise((resolve) => {
            const fallback = setTimeout(resolve, 3000);
            browser.once('exit', () => { clearTimeout(fallback); resolve(); });
          });
        }
        await rm(profile, { recursive: true, force: true, maxRetries: 3 });
      },
    };
  } catch (failure) {
    if (browser && !exited) browser.kill('SIGKILL');
    await rm(profile, { recursive: true, force: true, maxRetries: 3 });
    throw failure;
  }
}

// Connects to a running browser. close() drops the connection and the
// browser contexts opened through it, and leaves the browser running.
export async function connectBrowser(endpoint) {
  const socket = new WebSocket(endpoint);
  await new Promise((resolve, reject) => {
    socket.onopen = resolve;
    socket.onerror = () => reject(Error(`cannot connect to the browser at ${endpoint}`));
  });

  let nextId = 0;
  const waiting = new Map();
  const listeners = new Map();
  socket.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (message.id) {
      const pending = waiting.get(message.id);
      if (!pending) return;
      clearTimeout(pending.timer);
      waiting.delete(message.id);
      if (message.error) pending.reject(Error(`${pending.method}: ${JSON.stringify(message.error)}`));
      else pending.resolve(message.result);
    } else if (message.method) {
      (listeners.get(`${message.sessionId || ''}|${message.method}`) || []).forEach((listener) => listener(message.params));
    }
  };
  socket.onclose = () => {
    for (const [id, pending] of waiting) {
      clearTimeout(pending.timer);
      waiting.delete(id);
      pending.reject(Error(`${pending.method}: the browser closed the connection`));
    }
  };

  const command = (sessionId, method, params = {}, timeout = 60000) => new Promise((resolve, reject) => {
    const id = ++nextId;
    const timer = setTimeout(() => { waiting.delete(id); reject(Error(`Timeout ${method}`)); }, timeout);
    waiting.set(id, { resolve, reject, timer, method });
    socket.send(JSON.stringify(sessionId ? { id, method, params, sessionId } : { id, method, params }));
  });

  const contexts = new Set();
  const newPage = async () => {
    // A fresh context per page, so no storage or saved theme carries over
    // from one check into the next.
    const { browserContextId } = await command(null, 'Target.createBrowserContext', { disposeOnDetach: true });
    contexts.add(browserContextId);
    const { targetId } = await command(null, 'Target.createTarget', { url: 'about:blank', browserContextId });
    const { sessionId } = await command(null, 'Target.attachToTarget', { targetId, flatten: true });
    const page = makePage((method, params, timeout) => command(sessionId, method, params, timeout), (method, listener) => {
      const name = `${sessionId}|${method}`;
      if (!listeners.has(name)) listeners.set(name, []);
      listeners.get(name).push(listener);
    });
    page.close = async () => {
      if (!contexts.delete(browserContextId)) return;
      await command(null, 'Target.disposeBrowserContext', { browserContextId }, 10000).catch(() => {});
    };
    await page.send('Page.enable');
    await page.send('Runtime.enable');
    // Pages of one browser run side by side. Each acts as the focused
    // window, so focus does not depend on which page opened last.
    await page.send('Emulation.setFocusEmulationEnabled', { enabled: true });
    return page;
  };

  const close = async () => {
    await Promise.all([...contexts].map((browserContextId) => command(null, 'Target.disposeBrowserContext', { browserContextId }, 10000).catch(() => {})));
    contexts.clear();
    try { socket.close(); } catch { /* already closed */ }
  };

  return { endpoint, newPage, close };
}

// One page in a browser of its own, and page.close() stops that browser.
// With CRAFT_CDP_ENDPOINT set to the endpoint of a running browser, the page
// opens in a fresh context there instead, and page.close() closes only the
// context. The tests start Chromium once this way for many probe runs.
export async function launch(options = {}) {
  const shared = process.env.CRAFT_CDP_ENDPOINT;
  const browser = shared ? await connectBrowser(shared) : await launchBrowser(options);
  let page;
  try {
    page = await browser.newPage();
  } catch (failure) {
    await browser.close();
    throw failure;
  }
  const closePage = page.close;
  page.close = async () => {
    await closePage();
    await browser.close();
  };
  return page;
}

function makePage(send, on) {
  const evaluate = async (expression, timeout) => {
    const result = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true }, timeout);
    if (result.exceptionDetails) {
      const detail = result.exceptionDetails.exception?.description || result.exceptionDetails.text;
      throw Error(`Error in page: ${detail}`);
    }
    return result.result.value;
  };

  const viewport = (width, height, mobile = false) => send('Emulation.setDeviceMetricsOverride', {
    width, height, deviceScaleFactor: 1, mobile,
  });

  // Polls an expression inside the page until it is truthy and returns the
  // value, or the last falsy value after the timeout. One round trip covers
  // many checks. A navigation that drops the context makes the loop ask again.
  const until = async (expression, { timeout = 10000 } = {}) => {
    const deadline = Date.now() + timeout;
    const check = `(async () => {
      const stop = performance.now() + Math.min(1000, ${timeout});
      for (;;) {
        let value;
        try { value = (${expression}); } catch { value = undefined; }
        if (value || performance.now() > stop) return value ?? null;
        await new Promise((resolve) => setTimeout(resolve, 5));
      }
    })()`;
    let value = null;
    while (Date.now() < deadline) {
      try {
        value = await evaluate(check, timeout + 5000);
        if (value) return value;
      } catch {
        // The document is still changing.
        await sleep(10);
      }
    }
    return value;
  };

  const navigate = async (url, ready = "document.readyState === 'complete'", { timeout = 10000 } = {}) => {
    await send('Page.navigate', { url });
    // The page may rewrite its own anchor, so only the part before # must match.
    const loaded = await until(`location.href.split('#')[0] === ${JSON.stringify(url.split('#')[0])} && (${ready})`, { timeout });
    if (!loaded) throw Error(`${url} did not load in ${timeout / 1000} s: ${ready} stayed false`);
    await evaluate('document.fonts.ready.then(() => true)');
  };

  const key = async (name, code, keyCode) => {
    await send('Input.dispatchKeyEvent', { type: 'keyDown', key: name, code, windowsVirtualKeyCode: keyCode });
    await send('Input.dispatchKeyEvent', { type: 'keyUp', key: name, code, windowsVirtualKeyCode: keyCode });
  };

  const click = async (x, y) => {
    await send('Input.dispatchMouseEvent', { type: 'mouseMoved', x, y });
    await send('Input.dispatchMouseEvent', { type: 'mousePressed', x, y, button: 'left', clickCount: 1 });
    await send('Input.dispatchMouseEvent', { type: 'mouseReleased', x, y, button: 'left', clickCount: 1 });
  };

  return { send, on, evaluate, viewport, navigate, until, key, click };
}
