// Reopen the recorded seed 101 guest artifacts. No backend, guest, IFC parser or model calls.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { once } from 'node:events';
import { mkdtemp, readFile, realpath, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { startBrowser, until } from '../sandbox/loopback_browser.mjs';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const frontend = join(root, 'frontend');
const { build } = createRequire(join(frontend, 'package.json'))('esbuild');
const defaultBatch = '69eb7681-dc95-400f-a184-f3dabed2b82c';
const seed = 101;
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const readHashes = new Map();
async function original(path) {
  const file = join(root, path);
  assert.equal(await realpath(file), file, 'Expected a project-local artifact without redirects');
  const bytes = await readFile(file);
  readHashes.set(path, sha(bytes));
  return bytes;
}
const uuid = id => {
  assert.match(id, /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/);
  return id;
};
const args = process.argv.slice(2);
assert(!args.length || (args.length === 2 && args[0] === '--batch'), 'Usage: verify_geometry_viewer.mjs [--batch UUID]');
const batchId = uuid(args.length ? args[1] : defaultBatch);
const batchPath = `runtime/autonomous/${batchId}`;
const batch = JSON.parse(await original(`${batchPath}/batch.json`));
assert.equal(batch.id, batchId);
assert.equal(batch.status, 'finished');
if (batchId === defaultBatch) assert.equal(batch.label, '3-spatial');
assert.match(batch.label, /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/);
const targets = { A: ['floor', 1], B: ['element', 1], C: ['window', 4], D: ['furniture', 1], E: ['furniture', 6] };
assert.deepEqual(Object.keys(batch.fixtures).sort(), Object.keys(targets), 'Expected only the A–E baseline');
assert(batch.seeds.includes(seed) && batch.seeds.length <= 3 && batch.results.length <= 15);
assert(batch.results.every(row => Object.hasOwn(targets, row.case)));
const cases = {};
const routes = new Map();

async function validatedArtifact(id, expectedHash) {
  const folder = `runtime/sandbox/runs/${uuid(id)}`;
  const result = JSON.parse(await original(`${folder}/result.json`));
  assert.equal(result.job_id, id);
  assert.equal(result.status, 'succeeded');
  assert.equal(result.verification.status, 'passed');
  assert.equal(result.artifact_available, true);
  const ifc = await original(`${folder}/candidate.ifc`);
  const scene = await original(`${folder}/scene.json`);
  assert.equal(sha(ifc), expectedHash);
  assert.equal(result.file_hashes['candidate.ifc'], expectedHash);
  assert.equal(result.file_hashes['scene.json'], sha(scene));
  return { ifc, scene };
}

for (const [key, [kind, count]] of Object.entries(targets)) {
  const rows = batch.results.filter(row => row.case === key && row.seed === seed);
  assert.equal(rows.length, 1);
  assert.equal(rows[0].status, 'passed');
  const jobId = uuid(rows[0].job_id);
  const run = JSON.parse(await original(`${batchPath}/${jobId}/result.json`));
  assert.equal(run.job_id, jobId);
  assert.equal(run.status, 'passed');
  assert.equal(run.seed, seed);
  const fixture = batch.fixtures[key];
  assert.equal(run.input_sha256, fixture.input_sha256);
  assert.equal(run.request, fixture.request);
  assert.equal(run.validation.checker_sha256, fixture.checker_sha256);
  assert.equal(run.validation.passed, true);
  assert(Object.keys(run.validation.checks).length > 0);
  assert(Object.values(run.validation.checks).every(pass => pass === true));
  assert.equal(run.validation.input_sha256, run.input_sha256);
  const expected = run.candidate_sha256;
  assert.equal(run.validation.candidate_sha256, expected);
  const runnerId = run.runner.job_id;
  const checkerId = run.validation.checker_job_id;
  assert.notEqual(runnerId, checkerId);
  const { ifc, scene } = await validatedArtifact(runnerId, expected);
  const checked = await validatedArtifact(checkerId, expected);
  assert(ifc.equals(checked.ifc));
  assert(scene.equals(checked.scene));
  const { objects, warnings } = JSON.parse(scene);
  assert.deepEqual(warnings, []);
  assert.equal(new Set(objects.map(o => o.id)).size, objects.length);
  for (const obj of objects) {
    assert.match(obj.id, /^[0-9a-zA-Z_$]{22}$/);
    assert(obj.mesh.vertices.length && obj.mesh.indices.length);
    assert.equal(obj.mesh.indices.length % 3, 0);
    assert.equal(obj.mesh.vertices.length % 3, 0);
    assert(obj.mesh.vertices.every(Number.isFinite));
    assert(obj.mesh.indices.every(i => Number.isInteger(i) && i >= 0 && i < obj.mesh.vertices.length / 3));
  }
  const ids = objects.filter(o => o.kind === kind).map(o => o.id);
  assert.equal(ids.length, count);
  if (key === 'B') assert.deepEqual(ids, run.selected_ids);
  const path = `/archive/${key}`;
  routes.set(`/api${path}/scene`, ['application/json', scene]);
  routes.set(`/api${path}/ifc`, ['application/octet-stream', ifc, { 'Content-Disposition': `attachment; filename="${key}.ifc"` }]);
  cases[key] = {
    jobId, runnerId, checkerId, path, request: run.request, ids, model: run.model.name,
    inputSHA256: run.input_sha256, ifcSHA256: expected, sceneSHA256: sha(scene),
    checks: run.validation.checks, objects,
  };
}

// Only the surrounding archive caption and isolated object selection are test code.
// All five complete scenes use the unchanged SandboxDiagnostics.ResultViewer.
const header = Object.fromEntries(Object.entries(cases).map(([k, { objects, ...meta }]) => [k, meta]));
routes.set('/api/archive/header', ['application/json', JSON.stringify({ label: batch.label, seed, header })]);
const bundle = await build({
  absWorkingDir: frontend, bundle: true, write: false, minify: true, jsx: 'automatic',
  define: { 'process.env.NODE_ENV': '"production"' }, outfile: 'archive.js',
  stdin: { loader: 'tsx', resolveDir: frontend, contents: `
    import './src/styles.css';
    import { createRoot } from 'react-dom/client';
    import { ResultViewer } from './src/SandboxDiagnostics';
    import Viewer from './src/Viewer';
    import { request } from './src/api';
    const [, key, detail] = location.pathname.split('/');
    async function open() {
      const { label, seed, header } = await request('/archive/header');
      const row = header[key];
      const single = detail ? (await request(row.path + '/scene')).objects.filter(o => row.ids.includes(o.id)) : [];
      createRoot(document.getElementById('root')).render(<main className="main">
        <p className="archive-caption">NeuroBuild　/　{label}　·　seed {seed}　·　{row.model}　·　오프라인 검증 기록</p>
        <h1>{key}　{row.request}</h1>
        <p className="archive-meta">IFC SHA-256　{row.ifcSHA256}</p>
        <p className="archive-meta">Runner　{row.runnerId}　·　독립 검증　{row.checkerId}</p>
        {detail ? <>
          <p className="archive-detail">선택 객체만 표시　{row.ids[0]}　·　전체 장면에서 지붕을 제외한 상세 보기</p>
          <Viewer objects={single} selectedId={row.ids[0]} onSelect={()=>{}} onMove={()=>{}} preview={false}
              view="3d" onViewChange={()=>{}} moveDisabled sceneKey={row.runnerId} />
        </> : <ResultViewer jobId={row.runnerId} path={row.path} />}
      </main>);
    }
    open();
  ` },
});
for (const file of bundle.outputFiles) {
  const css = file.path.endsWith('.css');
  routes.set(css ? '/archive.css' : '/archive.js', [css ? 'text/css' : 'text/javascript', file.contents]);
}
const html = `<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>NeuroBuild / 보관 형상</title>
  <link rel="icon" href="data:,"><link rel="stylesheet" href="/archive.css">
  <style>
    .archive-caption {font-size:14px;color:#087361;font-weight:700;margin-bottom:10px}
    .archive-meta {font:13px/1.4 var(--mono);color:#52647a;margin-top:6px}
    .archive-detail {margin:18px 0;color:#087361;font-weight:600}
    main .nb-viewer {height:760px}
  </style></head><body><div id="root"></div><script src="/archive.js"></script></body></html>`;
for (const key of [...Object.keys(cases), 'D/detail']) routes.set('/' + key, ['text/html; charset=utf-8', html]);
const server = createServer((req, res) => {
  const asset = routes.get(req.url);
  if (req.method !== 'GET' || req.headers.host !== `127.0.0.1:${server.address().port}` || !asset) {
    res.writeHead(404).end();
    return;
  }
  const [mime, bytes, extra] = asset;
  res.writeHead(200, {
    'Content-Type': mime, 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
    'Content-Security-Policy': "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'",
    ...extra,
  }).end(bytes);
});

// Observe the actual position attribute and index buffer in WebGL2's main framebuffer.
// Identical meshes need distinct buffer pairs, regardless of draw order or render count.
function observeMeshes(expected) {
  const gl = WebGL2RenderingContext.prototype;
  const upload = gl.bufferData, draw = gl.drawElements;
  const positions = new WeakMap(), indices = new WeakMap();
  const groups = expected.map(({ vertices, triangles, count }) =>
    ({ vertices, triangles, count, vbos: new Set(), ebos: new Set(), draws: 0 }));
  const matches = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
  gl.bufferData = function (kind, data, ...rest) {
    const result = upload.call(this, kind, data, ...rest);
    if (this.canvas.closest('.nb-viewer') && data?.length) {
      if (kind === this.ARRAY_BUFFER) positions.set(this.getParameter(this.ARRAY_BUFFER_BINDING), data);
      if (kind === this.ELEMENT_ARRAY_BUFFER) indices.set(this.getParameter(this.ELEMENT_ARRAY_BUFFER_BINDING), data);
    }
    return result;
  };
  gl.drawElements = function (mode, count, ...rest) {
    const result = draw.call(this, mode, count, ...rest);
    if (mode !== this.TRIANGLES || !this.canvas.closest('.nb-viewer') ||
        this.getParameter(this.DRAW_FRAMEBUFFER_BINDING)) return result;
    const ebo = this.getParameter(this.ELEMENT_ARRAY_BUFFER_BINDING);
    const shader = this.getParameter(this.CURRENT_PROGRAM);
    const attr = this.getAttribLocation(shader, 'position');
    if (attr === -1 || !indices.has(ebo)) return result;
    const vbo = this.getVertexAttrib(attr, this.VERTEX_ATTRIB_ARRAY_BUFFER_BINDING);
    if (!positions.has(vbo)) return result;
    for (const group of groups) {
      if (group.triangles.length === count && matches(group.triangles, indices.get(ebo)) &&
          matches(group.vertices, positions.get(vbo))) {
        group.vbos.add(vbo);
        group.ebos.add(ebo);
        group.draws++;
      }
    }
    return result;
  };
  window.renderStats = () => groups.map(g => ({
    expected: g.count, positionBuffers: g.vbos.size, indexBuffers: g.ebos.size, mainDraws: g.draws,
  }));
}

const work = await mkdtemp(join(root, 'runtime/autonomous/geometry-viewer-'));
console.log(work);
const reports = [];
let browser;
try {
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const origin = `http://127.0.0.1:${server.address().port}`;
  browser = await startBrowser(work, origin);
  const { send, evaluate, exceptions, blocked } = browser;
  const chrome = (await send('Browser.getVersion')).product;
  for (const path of [...Object.keys(cases), 'D/detail']) {
    const [key, detail] = path.split('/');
    const { objects, ...meta } = cases[key];
    const rendered = detail ? objects.filter(o => meta.ids.includes(o.id)) : objects;
    const groups = new Map();
    for (const o of rendered) {
      const vertices = o.mesh.vertices.map((v, i) => Math.fround(Math.fround(v) - (i % 3 === 2 ? o.height / 2 : 0)));
      const triangles = o.mesh.indices;
      const hash = sha(JSON.stringify([vertices, triangles]));
      if (!groups.has(hash)) groups.set(hash, { vertices, triangles, count: 0, ids: [] });
      const group = groups.get(hash);
      group.count++;
      group.ids.push(o.id);
    }
    const { identifier } = await send('Page.addScriptToEvaluateOnNewDocument', {
      source: `(${observeMeshes.toString()})(${JSON.stringify([...groups.values()])})`,
    });
    const ready = () => evaluate(`location.pathname === '/${path}' && !!document.querySelector('.nb-viewer canvas') &&
      window.renderStats?.().every(g => g.positionBuffers >= g.expected && g.indexBuffers >= g.expected && g.mainDraws >= g.expected)`);
    await send('Page.navigate', { url: origin + '/' + path });
    await until(ready, `${path} WebGL mesh draws`);
    const caption = await evaluate("document.querySelector('.archive-caption').textContent");
    assert(caption.includes(batch.label) && caption.includes('seed ' + seed) && caption.includes(meta.model));
    assert.equal(await evaluate("document.querySelector('h1').textContent"), key + '　' + meta.request);
    const renderer = await evaluate(`(() => {
      const gl = document.querySelector('.nb-viewer canvas').getContext('webgl2');
      const info = gl.getExtension('WEBGL_debug_renderer_info');
      return { version: gl.getParameter(gl.VERSION), renderer: gl.getParameter(info?.UNMASKED_RENDERER_WEBGL ?? gl.RENDERER) };
    })()`);
    const checkHashes = await evaluate(`(async () => {
      const digest = async url => {
        const response = await fetch(url);
        if (!response.ok) throw new Error('Cannot read archive');
        return [...new Uint8Array(await crypto.subtle.digest('SHA-256', await response.arrayBuffer()))]
          .map(x => x.toString(16).padStart(2,'0')).join('');
      };
      const href = document.querySelector('a[download]')?.href;
      return { scene: await digest('/api/archive/${key}/scene'), ifc: href ? await digest(href) : null };
    })()`);
    assert.equal(checkHashes.scene, meta.sceneSHA256);
    assert.equal(checkHashes.ifc, detail ? null : meta.ifcSHA256);
    const select = `document.querySelector('.nb-viewer-footer select')`;
    const options = await evaluate(`[...${select}.options].map(o => o.value).filter(Boolean)`);
    assert.deepEqual(options, rendered.map(o => o.id));
    for (const id of meta.ids) {
      if (!detail) await evaluate(`(() => {
        const s = ${select};
        s.value = ${JSON.stringify(id)};
        s.dispatchEvent(new Event('change', { bubbles: true }));
      })()`);
      await evaluate('new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done(true))))');
      assert.equal(await evaluate(`${select}.value`), id);
    }
    const capture = await send('Page.captureScreenshot', { format: 'png' });
    const filename = path.replace('/', '-') + '.png';
    const png = Buffer.from(capture.data, 'base64');
    await writeFile(join(work, filename), png);
    const stats = await evaluate('window.renderStats()');
    await evaluate('window.previousDocument = true');
    await send('Page.reload', { ignoreCache: true });
    await until(async () => await evaluate('!window.previousDocument') && await ready(), `${path} reload`);
    await send('Page.removeScriptToEvaluateOnNewDocument', { identifier });
    assert.deepEqual(exceptions, []);
    assert.deepEqual(blocked, []);
    reports.push({
      ...meta, caption, scope: detail ? 'selected mesh only' : 'complete guest scene', renderer,
      browserSHA256: checkHashes, reload: true, filename, screenshotSHA256: sha(png),
      objects: rendered.map(({ id, name, kind, mesh }) => ({
        id, name, kind, vertices: mesh.vertices.length / 3, triangles: mesh.indices.length / 3,
      })),
      webgl: [...groups].map(([hash, group], i) => ({ meshSHA256: hash, ids: group.ids, ...stats[i] })),
    });
    console.log(filename, rendered.length, 'meshes, IFC', meta.ifcSHA256);
  }
  for (const [file, hash] of readHashes) assert.equal(sha(await readFile(join(root, file))), hash);
  const result = {
    passed: true, source: 'archived Hyper-V artifacts only', batchId, label: batch.label, seed, chrome,
    externalRequests: blocked.length, exceptions, unchangedFiles: Object.fromEntries(readHashes), reports,
  };
  await writeFile(join(work, 'result.json'), JSON.stringify(result, null, 2));
  await send('Browser.close').catch(() => {});
} catch (error) {
  const stats = await browser?.evaluate('window.renderStats?.()').catch(() => null);
  await writeFile(join(work, 'failure.json'), JSON.stringify({ error: String(error), stats, reports }, null, 2));
  console.error(stats);
  throw error;
} finally {
  browser?.close();
  server.close();
}
