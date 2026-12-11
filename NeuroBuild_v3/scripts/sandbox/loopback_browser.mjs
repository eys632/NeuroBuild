// Local Chrome protocol client shared by the real Viewer and Studio tests.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';

export async function until(check, label, timeout = 30_000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    const value = await check();
    if (value) return value;
    await sleep(200);
  }
  throw new Error(`Timed out: ${label}`);
}
export async function api(origin, path) {
  const response = await fetch(`${origin}${path}`, { signal: AbortSignal.timeout(30_000) });
  assert(response.ok, `HTTP ${response.status}: ${path}`);
  return response.json();
}

export async function startBrowser(work, origin) {
  assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin));
  let client, browser;
  const close = () => {
    client?.close();
    if (browser?.exitCode === null) browser.kill();
  };
  try {
    const profile = join(work, 'chrome-profile');
    browser = spawn('C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', [
      '--headless=new', '--no-first-run', '--no-default-browser-check', '--disable-background-networking',
      '--metrics-recording-only', '--disable-component-update', '--disable-sync', '--disable-extensions',
      '--disable-breakpad', '--proxy-server=http://127.0.0.1:1', '--proxy-bypass-list=127.0.0.1;localhost',
      '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1',
      '--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1', `--user-data-dir=${profile}`,
      '--enable-unsafe-swiftshader', '--use-gl=angle', '--use-angle=swiftshader', '--window-size=1366,1000', 'about:blank',
    ], { cwd: work, windowsHide: true, stdio: 'ignore' });
    const devTools = await until(() => readFile(join(profile, 'DevToolsActivePort'), 'utf8').catch(() => ''), 'Chrome');
    const tabs = await api(`http://127.0.0.1:${devTools.split(/\r?\n/)[0]}`, '/json/list');
    client = new WebSocket(tabs.find(target => target.type === 'page').webSocketDebuggerUrl);
    await new Promise((done, reject) => {
      client.addEventListener('open', done, { once: true });
      client.addEventListener('error', reject, { once: true });
    });
    const calls = new Map(), exceptions = [], blocked = [];
    let serial = 0;
    function send(method, params = {}) {
      return new Promise((done, reject) => {
        const id = ++serial;
        const timer = setTimeout(() => { calls.delete(id); reject(new Error(`${method} timeout`)); }, 35_000);
        calls.set(id, { done, reject, timer });
        client.send(JSON.stringify({ id, method, params }));
      });
    }
    client.addEventListener('message', ({ data }) => {
      const message = JSON.parse(data);
      if (message.method === 'Runtime.exceptionThrown') exceptions.push(message.params.exceptionDetails.text);
      if (message.method === 'Fetch.requestPaused') {
        const { requestId, request } = message.params;
        const external = new URL(request.url).origin !== origin;
        if (external) blocked.push(request.url);
        void (external ? send('Fetch.failRequest', { requestId, errorReason: 'BlockedByClient' })
          : send('Fetch.continueRequest', { requestId })).catch(() => {});
      }
      const entry = calls.get(message.id);
      if (!entry) return;
      clearTimeout(entry.timer);
      calls.delete(message.id);
      if (message.error) entry.reject(new Error(JSON.stringify(message.error)));
      else entry.done(message.result);
    });
    async function evaluate(expression) {
      const result = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
      assert(!result.exceptionDetails, JSON.stringify(result.exceptionDetails));
      return result.result.value;
    }
    await send('Runtime.enable');
    await send('Page.enable');
    await send('Fetch.enable', { patterns: [{ urlPattern: 'http://*' }, { urlPattern: 'https://*' }] });
    await send('Emulation.setDeviceMetricsOverride', { width: 1366, height: 1000, deviceScaleFactor: 1, mobile: false });
    return { send, evaluate, exceptions, blocked, close };
  } catch (error) {
    close();
    throw error;
  }
}
