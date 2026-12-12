// Run isolated browser tests with an ephemeral server, fresh DB and real VM.
// --model and --model-roof opt in to a single natural-language submission on a pinned synthetic IFC.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { api, startBrowser, until } from '../sandbox/loopback_browser.mjs';

const mode = process.argv[2] ?? '--direct';
assert(['--direct', '--legacy', '--model', '--model-roof'].includes(mode));
const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const base = join(root, 'runtime/autonomous');
await mkdir(base, { recursive: true });
const work = await mkdtemp(join(base, 'web-'));
console.log('Studio evidence', work);
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const liveDB = () => readFile(join(root, 'runtime/neurobuild.sqlite3')).then(sha256);
const previousHash = await liveDB();
const started = new Date().toISOString();
const report = { mode, started, checks: [], screenshots: [] };
const entries = ['frontend/dist/index.html'];
if (process.env.NEUROBUILD_REVIEW_BUILD === '1') entries.push('runtime/web-reassessment/frontend-dist/index.html');
if (process.env.NEUROBUILD_GENERAL_BUILD === '1') entries.push('runtime/generalization/ui-v2/index.html');
const sources = [
  'backend/open_agent.py', 'backend/open_intent.py', 'backend/open_evidence.py',
  'backend/open_delta.py', 'backend/open_survey.py', 'backend/quality_probes/open_delta.py',
  ...entries,
  'frontend/src/App.tsx', 'frontend/src/Admin.tsx', 'frontend/src/JobEvidence.tsx',
  'frontend/src/api.ts', 'frontend/src/Projects.tsx', 'frontend/src/Studio.tsx',
  'frontend/src/SandboxDiagnostics.tsx', 'frontend/src/styles.css', 'frontend/src/Viewer.tsx',
  'frontend/src/previewBounds.ts',
  'backend/autonomous_agent.py', 'backend/autonomous_web.py', 'backend/bim.py', 'backend/web_contract.py',
  'backend/contract_validation.py', 'backend/quality_probes/constraints.py', 'backend/main.py', 'backend/store.py',
  'backend/placement_guard.py', 'backend/agent_probes/bimkit.py', 'backend/bim_knowledge.py',
  'backend/operation_guide.py', 'backend/quality_probes/measure.py', 'backend/agent_probes/requirements.py',
  'backend/workflows.py', 'backend/sandbox_runner.py', 'backend/semantic_checks.py',
  'scripts/agent/verify_studio.mjs', 'scripts/sandbox/loopback_browser.mjs',
  'scripts/sandbox/viewer_host.py',
];
const sourceHashes = Object.fromEntries(await Promise.all(
  sources.map(async path => [path, sha256(await readFile(join(root, path)))])
));
await writeFile(join(work, 'source-hashes.json'), JSON.stringify(sourceHashes, null, 2));
const server = spawn(join(root, '.venv/Scripts/python.exe'), [
  '-B', join(root, 'scripts/sandbox/viewer_host.py'), work, mode === '--legacy' ? '--legacy' : '--studio',
], { cwd: root, windowsHide: true, env: {
  ...process.env, PYTHONIOENCODING: 'utf-8',
  NEUROBUILD_DESIGN_MODEL: process.env.NEUROBUILD_DESIGN_MODEL || 'qwen3-coder:30b',
  NEUROBUILD_REVIEW_MODEL: process.env.NEUROBUILD_REVIEW_MODEL || 'qwen3:4b',
} });
let browser, serverOutput = '';
server.stdout.on('data', data => { serverOutput += data; });
server.stderr.on('data', data => { serverOutput += data; });

const q = JSON.stringify;
const screenshot = async name => {
  const buffer = await browser.send('Page.captureScreenshot', { format: 'png' });
  await writeFile(join(work, name + '.png'), Buffer.from(buffer.data, 'base64'));
  report.screenshots.push(name + '.png');
};

async function exercise() {
  const [, port] = await until(() => serverOutput.match(/VIEWER_CHECK_PORT=(\d+)/), 'test server');
  const origin = `http://127.0.0.1:${port}`;
  await until(() => api(origin, '/api/health').catch(() => null), 'app ready');
  const status = await api(origin, '/api/agent/status');
  assert.equal(status.enabled, mode !== '--legacy');
  if (mode.startsWith('--model')) report.configured = status.models;
  assert.equal((await api(origin, '/api/sandbox/status')).status, 'ready');
  const head = () => api(origin, '/api/projects/demo');
  const revision = no => api(origin, `/api/projects/demo/revisions/${no}`);
  const initial = await head();
  assert.equal(initial.revision, 1);
  report.original = initial.ifc_sha256;
  browser = await startBrowser(work, origin);
  const { evaluate, send } = browser;
  const waitFor = (expression, label, timeout) => until(() => evaluate(expression), label, timeout);
  const selector = css => `document.querySelector(${q(css)})`;
  const click = async (scope, label) => {
    const button = `[...document.querySelectorAll(${q(scope + ' button')})]
      .find(node => node.textContent.trim() === ${q(label)} && !node.disabled)`;
    await waitFor(`!!(${button})`, 'enabled ' + label);
    await evaluate(`(${button}).click()`);
  };
  const value = async (css, input) => {
    const target = selector(css);
    await waitFor(`${target} && !${target}.disabled`, css);
    await evaluate(`(() => {
      const node=${target};
      Object.getOwnPropertyDescriptor(Object.getPrototypeOf(node), 'value').set.call(node,${q(input)});
      node.dispatchEvent(new Event(node.tagName==='SELECT'?'change':'input', {bubbles:true}));
    })()`);
    await waitFor(`${target}?.value===${q(input)}`, 'value of ' + css);
  };
  const viewRevision = async no => {
    const text = 'REV ' + String(no).padStart(2, '0');
    await waitFor(`${selector('.title-row .revision-tag')}?.textContent===${q(text)}`, text);
    await waitFor(`!!${selector('.nb-viewer-canvas canvas')} && window.studioDrawCount > 0`, 'WebGL draw');
    const model = await head();
    assert.equal(model.revision, no);
    return model;
  };
  async function chooseFile(path) {
    const { root: doc } = await send('DOM.getDocument');
    const { nodeId } = await send('DOM.querySelector', { nodeId: doc.nodeId, selector: 'input[type=file]' });
    await send('DOM.setFileInputFiles', { nodeId, files: [path] });
  }
  async function importFixture(path, expectedRevision, hash, viaHistory = false) {
    if (viaHistory) {
      await evaluate("location.hash='#projects'");
      await waitFor(`!!${selector('#history-file')}`, 'history import');
    }
    await chooseFile(path);
    if (viaHistory) {
      const base = await head();
      assert.equal(base.revision, expectedRevision - 1);
      await click('.history-import', `Revision ${expectedRevision}로 가져오기`);
    }
    const loaded = await viewRevision(expectedRevision);
    if (mode === '--legacy') {
      assert.equal(await storedHash(expectedRevision), hash);
    } else {
      assert(loaded.ifc_native);
      assert.equal(loaded.ifc_sha256, hash);
    }
    return loaded;
  }
  async function storedHash(no) {
    const response = await fetch(origin + '/api/projects/demo/revisions/' + no + '/ifc');
    assert.equal(response.status, 200);
    return sha256(Buffer.from(await response.arrayBuffer()));
  }
  async function download(fromPage, filename) {
    const file = join(work, filename);
    const download = await evaluate(`(async () => {
      const anchor = ${selector(fromPage)};
      const res = await fetch(anchor.href);
      const bytes = new Uint8Array(await res.arrayBuffer());
      let data = '';
      for (let i=0;i<bytes.length;i+=16384) data+=String.fromCharCode(...bytes.subarray(i,i+16384));
      return {ok:res.ok, disposition:res.headers.get('content-disposition'), bytes:btoa(data)};
    })()`);
    assert(download.ok);
    assert.match(download.disposition, /attachment/i);
    const bytes = Buffer.from(download.bytes, 'base64');
    await writeFile(file, bytes);
    return { file, hash: sha256(bytes) };
  }
  const topDownload = '.studio-heading a[download]';
  const select = '.nb-viewer-footer select';
  await send('Page.addScriptToEvaluateOnNewDocument', {source: `(() => {
    const proto=WebGL2RenderingContext.prototype;
    const draw=proto.drawElements;
    window.studioDrawCount=0;
    proto.drawElements=function(mode,...args) {
      if(mode===this.TRIANGLES && this.canvas.closest('.studio-main')) window.studioDrawCount++;
      return draw.call(this,mode,...args);
    };
  })()`});
  await send('Page.navigate', { url: origin + '/#studio' });
  await viewRevision(1);
  if (mode === '--legacy') {
    const modeSelect = selector('[aria-label="AI 실행 모드"]');
    await waitFor(`${modeSelect}?.value==='demo'`, 'fixed DEMO default');
    assert.equal(await evaluate(`!!${modeSelect}.querySelector('option[value="agent"]')`), false);
    const file = await download(topDownload, 'legacy-layout.ifc');
    report.original = file.hash;
    const malformed = join(work,'invalid.ifc');
    await writeFile(malformed, 'synthetic invalid IFC');
    await chooseFile(malformed);
    report.importFailure = await waitFor(`${selector('.feedback-error')}?.textContent`, 'invalid IFC rejected');
    assert(report.importFailure.includes('IFC'));
    assert.equal((await head()).revision, 1);
    report.checks.push('legacy-default', 'invalid-ifc-no-save');
    const imported = await importFixture(file.file, 2, file.hash);
    const item = imported.objects.find(obj=>obj.movable);
    assert(item?.mesh?.indices?.length);
    report.selected = item.id;
    await value(select, item.id);
    await value('input[aria-label="Y 좌표"]', String(Number((item.y + 0.35).toFixed(3))));
    await click('.coordinate-form', '이동 미리보기');
    await waitFor(`!!${selector('.nb-viewer-preview')}`, 'legacy imported preview');
    assert.equal((await head()).revision, 2);
    await screenshot('preview');
    await click('.plan-panel', '승인 및 저장');
    const saved = await viewRevision(3);
    const moved = saved.objects.find(obj=>obj.id === item.id);
    assert(moved?.mesh?.indices?.length);
    assert(Math.abs(moved.y - item.y - 0.35) < 0.001);
    assert.equal(moved.x, item.x);
    report.deltaY = moved.y - item.y;
    await send('Page.reload', {ignoreCache:true});
    await viewRevision(3);
    await value(select, item.id);
    await screenshot('committed');
    const output = await download(topDownload, 'committed.ifc');
    report.committed = output.hash;
    assert.notEqual(file.hash, output.hash);
    const reimported = await importFixture(output.file, 4, output.hash);
    assert.deepEqual(reimported.objects, saved.objects);
    report.reimported = await storedHash(4);
    assert.equal(await storedHash(1), file.hash);
    assert.equal(await storedHash(2), file.hash);
    assert.equal(await storedHash(3), output.hash);
    report.checks.push('isolated-import', 'read-only-preview', 'legacy-imported-move', 'reload',
      'download', 'reimport-same-mesh', 'original-retained');
    return;
  }
  await waitFor(`${selector('[aria-label="AI 실행 모드"]')}?.value==='agent'`, 'agent mode');
  let baseRevision;
  if (mode === '--direct') {
    const furniture = initial.objects.find(obj => obj.movable);
    assert(furniture);
    await value(select, furniture.id);
    const modeSelect = '[aria-label="AI 실행 모드"]';
    for (const requested of ['live', 'demo']) {
      await value(modeSelect, requested);
      assert.equal(await evaluate(`${selector('#object-picker')}.value`), furniture.id);
    }
    await click('.demo-scenarios', '선택 가구 X축 +1 m 이동 예제');
    await click('.chat-job', '설계안 미리보기');
    await waitFor(`!!${selector('.nb-viewer-preview')}`, 'legacy DEMO preview');
    const demo = await evaluate("fetch('/api/jobs').then(r=>r.json()).then(jobs=>jobs[0])");
    assert.equal(demo.mode, 'demo');
    assert.deepEqual(demo.model_calls, { design: 0, review: 0 });
    assert.equal(demo.selected_object_id, furniture.id);
    assert.equal(demo.command.object_id, furniture.id);
    await click('.plan-panel', '취소');
    await value(modeSelect, 'agent');
    assert.equal(await evaluate(`${selector('#object-picker')}.value`), furniture.id);
    assert.equal((await head()).ifc_sha256, initial.ifc_sha256);
    report.checks.push('legacy-mode-switch-selection', 'demo-no-model-preview-cancel');
    await click('.nb-viewer-modes', '평면');
    await waitFor(`${selector('.nb-viewer-modes button:nth-child(2)')}?.ariaPressed==='true'`, 'plan view');
    await evaluate(`${selector('.nb-viewer-canvas')}.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}))`);
    await waitFor(`!!${selector('.nb-viewer-preview')}`, 'legacy keyboard move');
    await click('.plan-panel', '승인 및 저장');
    const edited = await viewRevision(2);
    assert(Math.abs(edited.objects.find(obj => obj.id === furniture.id).x - furniture.x - 0.1) < 1e-5);
    report.checks.push('legacy-keyboard-move-2d');
    await click('.nb-viewer-modes', '3D');
    const exported = await download(topDownload, 'legacy.ifc');
    assert.equal(exported.hash, edited.ifc_sha256);
    baseRevision = await importFixture(exported.file, 3, exported.hash);
    const selected = baseRevision.objects.find(obj => obj.movable);
    assert(selected);
    assert.equal(selected.id, furniture.id);
    assert.equal(await evaluate(`${selector('#object-picker')}.value`), '');
    assert.equal(await evaluate(`${selector(modeSelect)}.disabled`), true);
    await value(select, selected.id);
    const move = async (delta, y = selected.y) => {
      await value('input[aria-label="X 좌표"]', String(Number((selected.x + delta).toFixed(3))));
      await value('input[aria-label="Y 좌표"]', String(y));
      await click('.coordinate-form', '이동 미리보기');
      await waitFor(`!!${selector('.candidate-summary')}`, 'IFC direct move preview');
    };
    const other = baseRevision.objects.find(obj => obj.movable && obj.id !== selected.id);
    assert(other);
    await move(other.x - selected.x, other.y);
    report.overlapWarning = await waitFor(`${selector('.overlap-warning')}?.textContent`, 'bounds warning');
    assert(report.overlapWarning.includes(selected.name) && report.overlapWarning.includes(other.name));
    await screenshot('overlap');
    await click('.plan-panel', '거절');
    await waitFor(`${selector('.feedback-success')}?.textContent.includes('거절')`, 'reject');
    assert.equal((await head()).ifc_sha256, baseRevision.ifc_sha256);
    report.checks.push('isolated-import', 'ifc-direct-reject-preserves-head');
    await move(0.5);
    assert.equal(await evaluate(`!!${selector('.overlap-warning')}`), false);
    report.checks.push('overlap-warning', 'floor-contact-no-warning');
    report.moved = { globalId: selected.id, x: selected.x, delta: 0.5 };
  } else {
    const roof = join(root, 'runtime/sandbox/runs/b23670e2-6af4-4618-8d83-857a19610374/candidate.ifc');
    const pinned = 'f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c';
    assert.equal(sha256(await readFile(roof)), pinned);
    baseRevision = await importFixture(roof, 2, pinned);
    if (mode === '--model-roof') {
      const selected = baseRevision.objects.find(obj => obj.id === '1cy2N7ou9Bvfbw5OKB2BtZ');
      assert(selected);
      await value(select, selected.id);
      report.moved = { globalId: selected.id, x: selected.x, delta: 2 };
      report.request = '선택한 지붕을 X축 방향으로 2m 이동해줘.';
    } else {
      report.request = '가로 5m, 세로 4m, 두께 20cm의 바닥을 생성해줘.';
    }
    await value('#prompt', report.request);
    await evaluate(`${selector('button[aria-label="설계 요청 보내기"]')}.click()`);
    report.jobId = await waitFor(`${selector('.chat-job')}?.dataset.job`, 'agent job');
    console.log('Submitted test job', report.jobId);
    await until(async () => {
      const job = await evaluate(`fetch('/api/jobs/'+${q(report.jobId)}).then(r=>r.json())`);
      assert.equal(job.mode, 'agent');
      if (['queued','running'].includes(job.status)) return false;
      report.jobStatus = job.status;
      report.modelCalls = job.model_calls;
      report.codeHashes = job.events.filter(e => e.kind === 'code').map(e => e.payload.code_sha256);
      report.models = [...new Set(job.events.map(e=>e.model).filter(Boolean))];
      report.roleCalls = job.events.filter(e => e.kind === 'model').map(event => ({
        role: event.role, model: event.model, digest: event.payload.digest, stage: event.payload.stage,
        durationMs: event.duration_ms, tokensPerSecond: event.payload.tokens_per_second,
        vramBytes: event.payload.vram_bytes,
      }));
      report.tools = job.events.filter(e => e.kind === 'tool').map(e => e.payload.name);
      report.executions = job.events.filter(e => e.kind === 'execution').map(event => ({
        id: event.payload.job_id, status: event.payload.status, ms: event.payload.duration_ms,
      }));
      if (job.status !== 'completed') {
        report.failureStatus = job.events.find(e=>e.kind === 'finish')?.payload.status;
        report.headPreserved = (await head()).ifc_sha256 === pinned;
        report.productionFileUnchanged = await liveDB() === previousHash;
        await click('.chat-job', '협업 기록');
        await waitFor(`!!${selector('.event-body summary')}`, 'collaboration log');
      }
      assert.equal(job.status, 'completed', job.error);
      assert(report.codeHashes.length > 0);
      assert(job.model_calls.design > 0 && job.model_calls.review > 0);
      for (const role of ['design', 'review']) {
        const calls = report.roleCalls.filter(call=>call.role===role);
        assert.equal(calls.length, job.model_calls[role]);
        assert(calls.every(call=>call.model===report.configured[role] && call.digest));
      }
      if (report.moved) assert.equal(job.selected_object_id, report.moved.globalId);
      report.checks.push('two-role-agent', 'generated-code');
      assert(job.candidate?.authorized);
      const verification = job.events.filter(e => e.kind === 'validation').at(-1).payload;
      assert.equal(verification.passed, true);
      assert(verification.checker_job_id && verification.checker_job_id !== report.executions.at(-1).id);
      assert.deepEqual(verification.checks, job.candidate.checks);
      assert.equal(verification.input_sha256, pinned);
      assert.equal(verification.candidate_sha256, job.candidate.sha256);
      report.independent = { id: verification.checker_job_id, ms: verification.checker_duration_ms, checks: verification.checks };
      report.checks.push('independent-identity');
      return true;
    }, 'model submission', 720_000);
    await click('.chat-job', 'IFC 후보 미리보기');
  }

  report.candidateId = await waitFor(`${selector('.candidate-summary')}?.dataset.candidate`, 'verified preview');
  const candidate = await evaluate(`fetch('/api/agent/candidates/'+${q(report.candidateId)}).then(r=>r.json())`);
  report.previewWarning = await evaluate(`${selector('.overlap-warning')}?.textContent || null`);
  const previousIds = new Set(baseRevision.objects.map(item => item.id));
  const target = mode === '--model' ? candidate.objects.find(obj=>!previousIds.has(obj.id))
    : candidate.objects.find(obj=>obj.id===report.moved.globalId);
  assert(target?.mesh?.indices?.length);
  if (mode !== '--model') {
    await value(select, '');
    const point = await evaluate(`(() => {
      const rect = ${selector('.nb-viewer-canvas canvas')}.getBoundingClientRect();
      return { x: rect.left+rect.width/2, y: rect.top+rect.height/2 };
    })()`);
    for (const type of ['mousePressed', 'mouseReleased']) {
      await send('Input.dispatchMouseEvent', { type, ...point, button: 'left', clickCount: 1 });
    }
    report.pointerPick = await waitFor(`${selector('#object-picker')}.value`, '3D raycast picked object');
    assert(candidate.objects.some(item=>item.id===report.pointerPick));
    if (mode === '--model-roof') assert.equal(report.pointerPick, target.id);
    report.checks.push('3d-pointer-pick');
  }
  await value(select, target.id);
  assert.equal(await evaluate(`${selector('#object-picker')}.value`), target.id);
  report.selected = target.id;
  if (report.moved) assert(Math.abs(target.x - report.moved.x - report.moved.delta) < 0.001);
  await evaluate(`${selector('.candidate-summary summary')}.click()`);
  await waitFor(`${selector('.candidate-summary')}?.textContent.includes(${q(candidate.ifc_sha256)})`, 'validation digest');
  const evidence = await evaluate(`JSON.parse(${selector('.candidate-summary pre')}.textContent)`);
  assert(Object.keys(evidence.검사).length && Object.values(evidence.검사).every(value => value === true));
  if (report.independent) assert.deepEqual(evidence.검사, report.independent.checks);
  report.checks.push('visible-independent-checks');
  const draws = await evaluate('window.studioDrawCount');
  await evaluate(`${selector('button[aria-label="도면 전체 맞춤"]')}.click()`);
  report.previewDraws = await waitFor(`window.studioDrawCount - ${draws} > 0 && window.studioDrawCount - ${draws}`, 'preview WebGL');
  const preview = await download(topDownload, 'preview.ifc');
  assert.equal(preview.hash, candidate.ifc_sha256);
  assert.notEqual(preview.hash, baseRevision.ifc_sha256);
  assert.equal((await head()).ifc_sha256, baseRevision.ifc_sha256);
  report.base = baseRevision.ifc_sha256;
  report.candidate = preview.hash;
  await screenshot('preview');
  await click('.plan-panel', '승인 및 저장');
  const newRevision = baseRevision.revision + 1;
  const approved = await viewRevision(newRevision);
  assert.equal(approved.ifc_sha256, preview.hash);
  assert.equal((await revision(baseRevision.revision)).ifc_sha256, baseRevision.ifc_sha256);
  report.committed = approved.ifc_sha256;
  report.checks.push('read-only-preview', 'selection', 'webgl', 'same-byte-approval', 'original-retained');
  await send('Page.reload', { ignoreCache: true });
  await viewRevision(newRevision);
  await value(select, target.id);
  const saved = await download(topDownload, 'committed.ifc');
  assert.equal(saved.hash, preview.hash);
  report.downloaded = saved.hash;
  await screenshot('committed');
  const imported = await importFixture(saved.file, newRevision + 1, preview.hash, mode === '--direct');
  assert.deepEqual(imported.objects, approved.objects);
  report.reimported = imported.ifc_sha256;
  report.checks.push('reload', 'download', 'reimport-same-mesh');
  if (mode === '--direct') {
    report.checks.push('reimport-via-project-history');
    await evaluate("location.hash='#projects'");
    const historyButton = selector(`button[aria-label="Revision ${baseRevision.revision} 조회"]`);
    await waitFor(`!!${historyButton}`, 'revision history');
    await evaluate(`${historyButton}.click()`);
    await waitFor(`${selector('.revision-preview')}?.textContent.includes(${q(report.base)})`, 'past revision digest');
    await waitFor(`!!${selector('.revision-preview canvas')}`, 'history scene');
    await screenshot('history');
    await click('.revision-preview', `Revision ${newRevision + 2}로 복원`);
    const restored = await viewRevision(newRevision + 2);
    assert.equal(restored.ifc_sha256, report.base);
    assert.equal((await revision(newRevision)).ifc_sha256, report.committed);
    report.restored = restored.ifc_sha256;
    report.checks.push('historical-read', 'append-only-revert');
    await value(select, target.id);
    await value('input[aria-label="X 좌표"]', String(Number((report.moved.x + 0.4).toFixed(3))));
    await click('.coordinate-form', '이동 미리보기');
    const staleId = await waitFor(`${selector('.candidate-summary')}?.dataset.candidate`, 'stale test candidate');
    await waitFor(`!!${selector('.plan-panel button.primary:enabled')}`, 'approval before concurrent change');
    const stalePath = '/api/agent/candidates/' + staleId;
    const staleHash = await evaluate(`fetch(${q(stalePath)}).then(r=>r.json()).then(c=>c.ifc_sha256)`);
    // A second writer imports a known file while the first editor keeps the candidate open.
    const next = await evaluate(`(async () => {
      const bytes=await fetch('/api/projects/demo/revisions/${newRevision}/ifc').then(r=>r.arrayBuffer());
      return fetch('/api/projects/demo/import?filename=other.ifc&base_revision=${restored.revision}', {
        method:'POST',headers:{'Content-Type':'application/octet-stream'},body:bytes
      }).then(r=>r.json());
    })()`);
    assert.equal(next.ifc_sha256, report.committed);
    await waitFor(`!!${selector('.plan-panel button.primary:disabled')} && !!${selector('.studio-heading button.primary:disabled')}
      && document.body.textContent.includes('기준 변경')`, 'head conflict');
    await screenshot('stale');
    const decision = { project_id: 'demo', base_revision: restored.revision, sha256: staleHash };
    const refusal = await evaluate(`fetch(${q(stalePath + '/approve')},{
      method:'POST',headers:{'Content-Type':'application/json'},body:${q(JSON.stringify(decision))}
    }).then(r=>r.status)`);
    assert.equal(refusal, 409);
    await click('.feedback-warning', '최신 Revision 열기');
    await viewRevision(next.revision);
    assert.equal((await head()).ifc_sha256, next.ifc_sha256);
    report.stale = { staleId, staleHash, refused: refusal, revision: next.revision, head: next.ifc_sha256 };
    report.checks.push('stale-disabled', 'stale-api-rejected', 'reload-current-revision');
    const priorJobs = await evaluate("[...document.querySelectorAll('.chat-job')].map(article=>article.dataset.job)");
    await value(select, target.id);
    await value('input[aria-label="X 좌표"]', String(Number((target.x + 0.2).toFixed(3))));
    await click('.coordinate-form', '이동 미리보기');
    report.cancelJob = await waitFor(`[...document.querySelectorAll('.chat-job')].find(
      article=>!${q(priorJobs)}.includes(article.dataset.job))?.dataset.job`, 'new movement');
    await evaluate("location.hash='#operations'");
    const cancelRow = `tr[data-job="${report.cancelJob}"]`;
    await click(cancelRow, '작업 취소');
    await waitFor(`${selector(cancelRow)}?.textContent.includes('취소') && !${selector(cancelRow + ' td:last-child button')}`, 'cancelled');
    const cancelled = await evaluate(`fetch('/api/jobs/'+${q(report.cancelJob)}).then(r=>r.json())`);
    assert.equal(cancelled.status, 'cancelled');
    assert(!cancelled.candidate);
    assert.equal((await head()).ifc_sha256, next.ifc_sha256);
    await screenshot('cancelled');
    report.checks.push('cancel-in-operations');
  } else {
    await click('.chat-job', '협업 기록');
    await waitFor(`!!${selector('.event-body summary')}`, 'collaboration log');
    for (const model of report.models) assert(await evaluate(`document.body.innerText.includes(${q(model)})`));
    await screenshot('roles');
    const codes = await waitFor(`(() => {
      const blocks = [...document.querySelectorAll('.event-body summary')].filter(s=>s.textContent.includes('Python'));
      if (!blocks.length) return false;
      blocks.at(-1).parentElement.open=true;
      blocks.at(-1).scrollIntoView({block:'center'});
      return blocks.map(block=>block.parentElement.querySelector('pre').textContent);
    })()`, 'recorded submission');
    assert.deepEqual(codes.map(code=>sha256(Buffer.from(code))), report.codeHashes);
    await screenshot('collaboration');
    report.checks.push('model-code-display');
  }
  await evaluate("location.hash='#monitoring'");
  await waitFor(`${selector('#sandbox-diagnostics-title')}?.closest('header')?.textContent.includes('VM 준비 완료')`, 'VM telemetry');
  await waitFor("document.querySelectorAll('.table-scroll tbody tr').length >= 2", 'Ollama telemetry');
  report.monitor = await evaluate(`({
    metrics: [...document.querySelectorAll('.monitor-metrics article')].map(node=>node.innerText),
    models: [...document.querySelectorAll('.table-scroll tbody tr')].slice(0,2).map(node=>node.innerText)
  })`);
  if (mode !== '--direct') {
    for (const model of report.models) assert(report.monitor.models.some(row=>row.includes(model)));
  }
  await screenshot('monitoring');
  await evaluate("location.hash='#operations'");
  await waitFor(`document.body.textContent.includes('현재 브라우저 세션')`, 'current owner session');
  await click('.page-heading', '신규 요청 일시 중지');
  await click('.page-heading', '신규 요청 재개');
  await waitFor(`document.body.textContent.includes('신규 요청 접수 중')`, 'service resumed');
  if (report.cancelJob) {
    const finalState = await evaluate(`fetch('/api/jobs/'+${q(report.cancelJob)}).then(r=>r.json())`);
    assert.equal(finalState.status, 'cancelled');
    assert(!finalState.candidate);
    assert.equal((await head()).ifc_sha256, report.stale.head);
  }
  report.checks.push('monitoring', 'session', 'pause-resume');
  assert.equal((await revision(1)).ifc_sha256, report.original);
}

try {
  await exercise();
  assert.equal(await liveDB(), previousHash);
  for (const file of entries) assert.equal(sha256(await readFile(join(root, file))), sourceHashes[file]);
  assert.deepEqual(browser.exceptions, []);
  assert.deepEqual(browser.blocked, []);
  report.externalPageRequests = browser.blocked.length;
  report.productionFileUnchanged = true;
  report.passed = true;
  console.log(JSON.stringify(report));
} catch (error) {
  report.passed = false;
  report.error = error.stack;
  if (browser) {
    report.exceptions = browser.exceptions;
    await screenshot('failure').catch(() => {});
  }
  await writeFile(join(work, 'server.log'), serverOutput);
  throw error;
} finally {
  report.finished = new Date().toISOString();
  await writeFile(join(work, 'result.json'), JSON.stringify(report, null, 2));
  await browser?.send('Browser.close').catch(() => {});
  browser?.close();
  if (server.exitCode === null) server.kill();
}
