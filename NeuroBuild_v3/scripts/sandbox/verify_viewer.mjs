// Verify a real Phase 1 smoke result or a recorded Phase 2 attempt (--agent UUID).
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { dirname, join, resolve } from 'node:path';
import { api, startBrowser, until } from './loopback_browser.mjs';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../..');
assert(process.argv[2], 'Pass a real phase1-smoke-*.json path or --agent followed by an experiment UUID');
const isAgent = process.argv[2] === '--agent';
const uuid = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/;
if (isAgent) assert(uuid.test(process.argv[3]), 'Expected a canonical experiment UUID');
const evidencePath = isAgent ? join(root, 'runtime/agent-experiments', process.argv[3], 'attempt.json') : resolve(process.argv[2]);
if (!isAgent) assert.equal(dirname(evidencePath), join(root, 'runtime', 'sandbox'));
const evidence = JSON.parse(await readFile(evidencePath, 'utf8'));
if (isAgent) {
  assert.equal(evidence.job_id, process.argv[3]);
  assert.notEqual(evidence.status, 'pending');
} else {
  assert.equal(evidence.allPassed, true, 'Complete the real guest checks first');
  assert.equal(evidence.modifyIfc.job_id, evidence.viewerJobId);
  assert.equal(evidence.modifyIfc.verification.status, 'passed');
}
const jobId = isAgent ? evidence.job_id : evidence.viewerJobId;
const runnerJob = isAgent ? evidence.runner?.job_id : jobId;
const hasIfc = !isAgent || Boolean(evidence.candidate_sha256 && evidence.runner?.artifact_available);
if (hasIfc) assert(uuid.test(runnerJob), 'Missing verified runner identity');
const expectedIfc = hasIfc ? await readFile(join(root, 'runtime/sandbox/runs', runnerJob, 'candidate.ifc')) : null;
const sha256 = data => createHash('sha256').update(data).digest('hex');
if (isAgent && hasIfc) assert.equal(sha256(expectedIfc), evidence.candidate_sha256);
const parent = join(root, 'runtime/sandbox/viewer-checks');
await mkdir(parent, { recursive: true });
const work = await mkdtemp(join(parent, 'run-'));
const protectedFiles = ['runtime/neurobuild.sqlite3', 'frontend/dist/index.html'];
const digests = () => Promise.all(protectedFiles.map(async p => sha256(await readFile(join(root, p)))));
const before = await digests();
let browser, serverOutput = '';
const server = spawn(join(root, '.venv/Scripts/python.exe'), ['-B', join(here, 'viewer_host.py'), work], {
  cwd: root, windowsHide: true,
});
server.stdout.on('data', data => { serverOutput += data; });
server.stderr.on('data', data => { serverOutput += data; });

try {
  const [, port] = await until(() => serverOutput.match(/VIEWER_CHECK_PORT=(\d+)/), 'test server');
  const origin = `http://127.0.0.1:${port}`;
  await until(() => api(origin, '/api/health').catch(() => null), 'app ready');
  const ready = await api(origin, '/api/sandbox/status');
  assert.equal(ready.status, 'ready', ready.detail);
  if (!isAgent) assert.equal(ready.latest.job_id, jobId, 'Run the browser check immediately after the guest checks');
  const base = isAgent ? `/api/agent-experiments/${jobId}` : `/api/sandbox/jobs/${jobId}`;
  let object;
  if (hasIfc) {
    const scene = await api(origin, `${base}/scene`);
    const preferredKind = { A: 'floor', C: 'window', D: 'furniture', E: 'furniture' }[evidence.case_id];
    object = isAgent ? scene.objects.find(item => item.kind === preferredKind) ?? scene.objects[0]
      : scene.objects.find(item => item.name === 'Phase 1 triangular roof');
    assert(object?.mesh.indices.length);
    if (!isAgent) {
      assert.equal(object.mesh.vertices.length, 18);
      assert.equal(object.mesh.indices.length, 24);
    }
  }
  const initialRevision = (await api(origin, '/api/projects/demo')).revision;
  browser = await startBrowser(work, origin);
  const { send, evaluate, exceptions, blocked } = browser;
  const panelSelector = isAgent ? 'section[aria-labelledby="agent-diagnostics-title"]' : 'section[aria-labelledby="sandbox-diagnostics-title"]';
  const panel = `document.querySelector(${JSON.stringify(panelSelector)})`;
  const contentSelector = isAgent ? `${panelSelector} article[data-experiment="${jobId}"]` : panelSelector;
  await send('Page.addScriptToEvaluateOnNewDocument', { source: `(() => {
    const indices = ${JSON.stringify(object?.mesh.indices ?? [])};
    const target = ${JSON.stringify(contentSelector)};
    const meshBuffers = new WeakSet();
    window.sandboxBrowserCheck = { meshUploads: 0, meshDraws: 0 };
    const proto = WebGL2RenderingContext.prototype;
    const upload = proto.bufferData, draw = proto.drawElements;
    proto.bufferData = function (type, data, ...rest) {
      if (this.canvas.closest(target) && type === this.ELEMENT_ARRAY_BUFFER && data?.length === indices.length &&
          indices.every((value, i) => value === data[i])) {
        const buffer = this.getParameter(this.ELEMENT_ARRAY_BUFFER_BINDING);
        if (buffer) { meshBuffers.add(buffer); window.sandboxBrowserCheck.meshUploads++; }
      }
      return upload.call(this, type, data, ...rest);
    };
    proto.drawElements = function (mode, count, ...rest) {
      if (this.canvas.closest(target) && mode === this.TRIANGLES && count === indices.length &&
          meshBuffers.has(this.getParameter(this.ELEMENT_ARRAY_BUFFER_BINDING))) window.sandboxBrowserCheck.meshDraws++;
      return draw.call(this, mode, count, ...rest);
    };
  })();` });
  await send('Page.navigate', { url: `${origin}/#monitoring` });
  const selectAttempt = async () => {
    if (!isAgent) return;
    await until(() => evaluate(`(() => {
      const group = (${panel});
      const selector = group?.querySelector('.job-select select');
      if (!selector) return false;
      const id = ${JSON.stringify(jobId)};
      if (![...selector.options].some(option => option.value === id)) {
        [...group.querySelectorAll('button')].find(button => button.textContent === '이전 기록' && !button.disabled)?.click();
        return false;
      }
      selector.value = id; selector.dispatchEvent(new Event('change', { bubbles: true }));
      return true;
    })()`), 'archived experiment option');
  };
  await selectAttempt();
  const content = `document.querySelector(${JSON.stringify(contentSelector)})`;
  const terms = isAgent ? [jobId, evidence.request, evidence.code, evidence.model?.name,
    evidence.error, ...(evidence.tools ?? []).map(tool => tool.name)].filter(Boolean) : ['VM 준비 완료', '검증 통과', jobId];
  const checkPanel = () => evaluate(`Boolean(${content}) && ${JSON.stringify(terms)}
    .every(term => (${content}).textContent.includes(term)) && ${hasIfc
    ? 'window.sandboxBrowserCheck.meshUploads > 0 && window.sandboxBrowserCheck.meshDraws > 0'
    : `!(${panel}).querySelector('a[download]')`}`);
  await until(checkPanel, 'recorded result in the existing Viewer');
  if (isAgent && evidence.code) {
    const displayedCode = await evaluate(`(() => {
      const summary = [...(${content}).querySelectorAll('summary')].find(node => node.textContent === '생성된 Python 코드');
      summary.click();
      return summary.parentElement.open ? summary.parentElement.querySelector('pre').textContent : '';
    })()`);
    assert.equal(sha256(Buffer.from(displayedCode, 'utf8')), evidence.code_sha256);
  }
  if (hasIfc) {
    await evaluate(`(() => { const selector = (${panel}).querySelector('.nb-viewer-footer select');
      selector.value = ${JSON.stringify(object.id)}; selector.dispatchEvent(new Event('change', { bubbles: true }));
      (${panel}).querySelector('.nb-viewer').scrollIntoView({ block: 'center' }); })()`);
    assert.equal(await evaluate(`(${panel}).querySelector('.nb-viewer-footer select').value`), object.id);
    const download = await evaluate(`fetch((${panel}).querySelector('a[download]').getAttribute('href')).then(async r => ({
      status:r.status, disposition:r.headers.get('content-disposition'), hash:Array.from(new Uint8Array(
        await crypto.subtle.digest('SHA-256', await r.arrayBuffer()))).map(x => x.toString(16).padStart(2,'0')).join('') }))`);
    assert.equal(download.status, 200);
    assert.match(download.disposition, /attachment/);
    assert.equal(download.hash, sha256(expectedIfc));
  } else {
    await evaluate(`(${panel}).scrollIntoView({ block: 'start' })`);
  }
  const webgl = await evaluate('window.sandboxBrowserCheck');
  const screenshot = await send('Page.captureScreenshot', { format: 'png' });
  await writeFile(join(work, 'sandbox-diagnostics-real.png'), Buffer.from(screenshot.data, 'base64'));
  await send('Page.reload', { ignoreCache: true });
  await selectAttempt();
  await until(checkPanel, 'real guest result after reload');
  assert.equal((await api(origin, '/api/projects/demo')).revision, initialRevision);
  assert.deepEqual(await digests(), before);
  assert.deepEqual(exceptions, []);
  assert.deepEqual(blocked, []);
  const result = {
    passed: true, proof: hasIfc ? 'real Hyper-V artifact, real API, Chrome WebGL' : 'real attempt record, real API, Chrome',
    evidence: evidencePath, jobId, runnerJob, vmStatus: ready.status, webgl,
    ...(isAgent ? { status: evidence.status, model: evidence.model?.name, caseId: evidence.case_id } : {phase1Evidence: evidencePath}),
    ...(isAgent ? { codeSHA256: evidence.code_sha256 } : {}),
    selectedObject: object?.id, ifcSHA256: hasIfc ? sha256(expectedIfc) : null, reload: true, unchanged: protectedFiles,
    externalPageRequests: blocked.length, screenshot: join(work, 'sandbox-diagnostics-real.png'),
  };
  await writeFile(join(work, 'result.json'), JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result, null, 2));
  await send('Browser.close').catch(() => {});
} catch (error) {
  await writeFile(join(work, 'failure.json'), JSON.stringify({ error: String(error), serverOutput }, null, 2));
  console.error(`Browser verification failed. Evidence: ${work}`);
  throw error;
} finally {
  browser?.close();
  if (server.exitCode === null) server.kill();
}
