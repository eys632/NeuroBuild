// Sequential development trials against a dedicated loopback workbench.
// node scripts/agent/verify_general.mjs --url http://127.0.0.1:8094 --workspace general-test-q \
//   --cases runtime/generalization/cases.json --out runtime/generalization/new-trial
// Only literal approve:true exercises the approval UI. Drafts receive negative HTTP probes.
// An approval here measures the
// scratch app's workflow. Never count a successful click as architectural correctness.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, readFile, realpath, stat, writeFile } from 'node:fs/promises';
import { basename, dirname, join, relative, resolve, isAbsolute, sep } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { startBrowser, until } from '../sandbox/loopback_browser.mjs';

const here = fileURLToPath(import.meta.url);
const root = resolve(dirname(here), '../..');
const runtime = join(root, 'runtime');
const { values: args } = parseArgs({
  options: Object.fromEntries(['url','workspace','cases','out'].map(k => [k,{type:'string'}])),
});
assert(Object.values(args).length === 4 && Object.values(args).every(Boolean), 'Require --url --workspace --cases --out');
const origin = args.url.replace(/\/$/, '');
assert.equal(origin, 'http://127.0.0.1:8094', 'Use only the dedicated experiment server');
const workspace = /^[\w-]+$/.test(args.workspace) ? join(runtime, 'autonomous', args.workspace) : resolve(args.workspace);
assert.match(basename(workspace), /^general-test-[a-zA-Z0-9_-]{1,51}$/);
assert.equal(dirname(workspace), join(runtime, 'autonomous'));
const dbFile = join(workspace, 'neurobuild.sqlite3');
assert.equal(await realpath(dbFile), dbFile);
assert.equal((await stat(dbFile)).nlink, 1);
const out = resolve(args.out);
const under = (path, parent) => {
  const rel = relative(parent, path);
  return !!rel && !isAbsolute(rel) && rel !== '..' && !rel.startsWith('..' + sep);
};
assert(under(out, join(runtime, 'generalization')), 'Write trials under runtime/generalization');
const sha = data => createHash('sha256').update(data).digest('hex');
const q = JSON.stringify;
const now = () => new Date().toISOString();
const write = (file, data) => writeFile(file, q(data, null, 2) + '\n');
const casesBytes = await readFile(args.cases);
const { cases } = JSON.parse(casesBytes.toString('utf8').replace(/^\uFEFF/, ''));
assert(Array.isArray(cases) && cases.length && cases.length <= 100);
const ids = new Set(['chrome-profile']);
for (const spec of cases) {
  assert(typeof spec.id === 'string' && /^[\w-]{1,64}$/.test(spec.id) && !ids.has(spec.id.toLowerCase()));
  ids.add(spec.id.toLowerCase());
  assert(typeof spec.request === 'string' && spec.request.trim() === spec.request && spec.request.length > 0 && spec.request.length <= 2000);
  assert(spec.approve === undefined || typeof spec.approve === 'boolean');
  assert(spec.requires === undefined || typeof spec.requires === 'string' && spec.requires.length > 0);
  assert(spec.select == null || typeof spec.select === 'string');
}
await mkdir(dirname(out), { recursive: true });
assert.equal(await realpath(dirname(out)), dirname(out));
await mkdir(out); // Never append to a prior trial or silently replace its evidence.
await writeFile(join(out, 'cases.json'), casesBytes);
const record = {
  started: now(), origin, workspace: basename(workspace), casesSHA256: sha(casesBytes),
  harnessSHA256: sha(await readFile(here)), reports: [],
};
const save = () => write(join(out, 'trial.json'), record);
await save();
console.log('Browser evidence', out);

const db = new DatabaseSync(dbFile, { readOnly: true, allowExtension: false });
db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=3000');
const query = (sql,...data) => db.prepare(sql).get(...data);
const localSHA = rev => sha(query("SELECT ifc FROM project_revisions WHERE project_id='demo' AND revision=?", rev).ifc);
const head = async () => {
  const response = await fetch(origin + '/api/projects/demo', { redirect: 'error', signal: AbortSignal.timeout(20000) });
  assert.equal(response.status, 200);
  const project = await response.json();
  assert.equal(project.id, 'demo');
  assert.equal(project.revision, query("SELECT revision FROM projects WHERE id='demo'").revision);
  assert.equal(project.ifc_sha256, localSHA(project.revision));
  return project;
};
const pinned = new Map();
function pin(project) {
  const before = pinned.get(project.revision);
  if (before) assert.equal(before, project.ifc_sha256);
  pinned.set(project.revision, project.ifc_sha256);
}
function compare(initial, preview) {
  const old = new Map(initial.objects.map(o => [o.id, o]));
  const fresh = new Map(preview.objects.map(o => [o.id, o]));
  assert.equal(fresh.size, preview.objects.length);
  const summaries = [];
  const added = [], changed = [], removed = [];
  for (const [id, o] of fresh) {
    const { mesh, ...detail } = o;
    assert(mesh?.vertices.length && mesh?.indices.length, 'Incomplete guest mesh');
    summaries.push({ ...detail, vertexCount: mesh.vertices.length / 3, triangles: mesh.indices.length / 3 });
    if (!old.has(id)) added.push(id);
    else {
      const prior = old.get(id);
      const keys = ['x','y','z','width','depth','height','rotation','name'];
      if (keys.some(k => typeof o[k] === 'number' && typeof prior[k] === 'number'
        ? Math.abs(o[k] - prior[k]) > 1e-6 : o[k] !== prior[k]) ||
        (prior.mesh && q(prior.mesh) !== q(mesh))) changed.push(id);
    }
  }
  for (const id of old.keys()) if (!fresh.has(id)) removed.push(id);
  return { added, changed, removed, summaries };
}

let browser, session, last = null;
const picker = '.nb-viewer-footer select';
const node = css => `document.querySelector(${q(css)})`;
const evaluate = script => browser.evaluate(script);
const wait = (script, label, timeout) => until(() => evaluate(script), label, timeout);
const data = path => evaluate(`(async() => {
  const response = await fetch(${q(path)}, {cache:'no-store',redirect:'error'});
  if (!response.ok) throw new Error('HTTP ' + response.status);
  return response.json();
})()`);
const set = async (css, value) => {
  const sel = node(css);
  await wait(`!!${sel} && !${sel}.disabled`, css);
  await evaluate(`(() => {
    const el=${sel};
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value').set.call(el, ${q(value)});
    el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}));
  })()`);
  await wait(`${sel}?.value===${q(value)}`, css + ' applied');
};
const click = async (scope, label) => {
  const button = `[...document.querySelectorAll(${q(scope+' button')})].find(b=>!b.disabled && b.textContent.includes(${q(label)}))`;
  await wait('!!' + button, label);
  await evaluate(`(${button}).click()`);
};
const shot = async (folder, label) => {
  const capture = await browser.send('Page.captureScreenshot', { format:'png' });
  await writeFile(join(folder, label + '.png'), Buffer.from(capture.data, 'base64'));
};
async function ready(revision) {
  const tag = 'REV ' + String(revision).padStart(2, '0');
  await wait(`${node('.title-row .revision-tag')}?.textContent===${q(tag)}
    && !!${node('.nb-viewer-canvas canvas')} && window.studioDrawCount>0`, tag);
  await wait(`${node('[aria-label="AI 실행 모드"]')}?.value==='agent'`, 'IFC agent');
}
async function reload(revision) {
  const old = await evaluate('window.testPageID');
  await browser.send('Page.reload', { ignoreCache:true });
  await until(() => evaluate(`!!window.testPageID && window.testPageID!==${q(old)}`).catch(() => false), 'reload');
  await ready(revision);
}
async function confirmTarget(project) {
  // The browser creates its own random tab ID. A matching heartbeat inside the
  // named scratch DB proves the origin did not resolve to another workbench.
  assert.equal(await evaluate('location.origin'), origin);
  const tab = await evaluate("sessionStorage.getItem('neurobuild-session')");
  assert(tab && tab === session);
  await until(() => query('SELECT id FROM browser_sessions WHERE id=?', session), 'scratch workspace heartbeat', 10000);
  const current = await head();
  assert.equal(current.revision, project.revision);
  assert.equal(current.ifc_sha256, project.ifc_sha256);
}
async function download(folder, label) {
  const base64 = await evaluate(`(async () => {
    const response=await fetch(${node('.studio-heading a[download]')}.href,{cache:'no-store',redirect:'error'});
    if(!response.ok || !response.headers.get('content-disposition')?.includes('attachment')) return null;
    const bytes = new Uint8Array(await response.arrayBuffer());
    let result='';
    for(let i=0;i<bytes.length;i+=16384)result+=String.fromCharCode(...bytes.subarray(i,i+16384));
    return btoa(result);
  })()`);
  assert(base64);
  const bytes = Buffer.from(base64,'base64');
  await writeFile(join(folder, label + '.ifc'), bytes);
  return sha(bytes);
}
async function importFile(path, initial) {
  const file = await realpath(resolve(root, path));
  assert(under(file,runtime) && /\.ifc$/i.test(file) && (await stat(file)).size <= 16*1024*1024);
  const expected = sha(await readFile(file));
  const { root:doc } = await browser.send('DOM.getDocument');
  const { nodeId } = await browser.send('DOM.querySelector', {nodeId:doc.nodeId, selector:'.studio-heading input[type=file]'});
  assert(nodeId>0);
  await confirmTarget(initial);
  await browser.send('DOM.setFileInputFiles', {nodeId, files:[file]});
  await ready(initial.revision + 1);
  const loaded = await head();
  assert.equal(loaded.revision, initial.revision + 1);
  assert.equal(loaded.ifc_sha256, expected);
  assert(loaded.ifc_native && loaded.ifc_scene_bound);
  pin(loaded);
  return loaded;
}

async function verifyDraft(initial, report, c) {
  // A negative probe with a valid owner and all matching fields. A generic stale
  // revision or malformed decision must not masquerade as a draft guard.
  await confirmTarget(initial);
  assert.equal(report.agentStatus,'draft');
  assert.equal(c.versions.stage,'draft');
  const decision = {project_id: initial.id, base_revision: initial.revision,
    sha256: c.sha256, contract_sha256: c.versions.contract};
  const path = '/api/agent/candidates/' + c.id;
  report.draftProbes = await evaluate(`(async () => {
    const path=${q(path)};
    async function probe(route, options) {
      const response=await fetch(path + route,{cache:'no-store',redirect:'error',...options});
      return {status:response.status, detail:response.status===409 ? (await response.json()).detail : null};
    }
    const download=await probe('/ifc',{});
    const approve=await probe('/approve',{method:'POST',headers:{'Content-Type':'application/json'},
      body:${q(q(decision))}});
    return {download,approve};
  })()`);
  for (const result of Object.values(report.draftProbes)) {
    assert.equal(result.status,409);
    assert.match(result.detail,/초안/);
  }
  assert.equal(query('SELECT approved_revision FROM ifc_candidates WHERE id=?',c.id)?.approved_revision,null);
  await confirmTarget(initial);
}

const captured = new Set();
async function timeline(report, job, folder) {
  if (captured.has(report.outcome)) return;
  captured.add(report.outcome);
  const article = '.chat-job[data-job="' + job.id + '"]';
  try {
    await click(article,'협업 기록');
    await wait(`${node('.job-select select')}?.value===${q(job.id)}
      && document.querySelectorAll('.event-list .event-body').length>=${job.events.length}`,'collaboration events');
    const elements = await evaluate(`(() => {
      const all=css=>[...document.querySelectorAll(css)];
      const source=kind=>all('.event-body [data-source="'+kind+'"] pre').map(n=>n.textContent);
      const validation=all('.event-body details').filter(d=>d.querySelector('summary')?.textContent==='독립 검사 항목별 결과');
      validation.forEach(d=>{d.open=true;});
      all('.event-body details[data-source]').forEach(d=>{d.open=true;});
      all('.event-body details').filter(d=>d.querySelector('summary')?.textContent==='조사 결과와 오류').forEach(d=>{d.open=true;});
      return {request:document.querySelector('.panel > .event-content > strong')?.textContent,
        sources:{investigate:source('investigate'),code:source('code')},
        validation:validation.map(d=>[...d.querySelectorAll('li')].map(el=>el.textContent)),
        observed:all('.requirements-evidence section').map(el=>el.innerText),
        changes:document.querySelector('.panel > .event-content .measured-changes')?.innerText,
        summary:document.querySelector('.panel > .event-content')?.innerText};
    })()`);
    await write(join(folder,'timeline.json'),elements);
    await shot(folder,'timeline');
    const focus = {
      investigate:".event-body details[data-source='investigate']",
      code:".event-body details[data-source='code']",
      validation:'.event-body details:has(ul)',
      assessment:'.event-body .requirements-evidence',
    };
    for (const [name, css] of Object.entries(focus)) {
      const visible = await evaluate(`(async() => {
        const target=[...document.querySelectorAll(${q(css)})].at(-1);
        if (!target) return false;
        target.scrollIntoView({block:'center',behavior:'instant'});
        await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
        const rect=target.getBoundingClientRect();
        return rect.height>0 && rect.bottom>0 && rect.top<window.innerHeight;
      })()`);
      assert(visible, 'Missing visible collaboration record for ' + name);
      await shot(folder,'timeline-'+name);
    }
    report.timeline = {jobId:job.id, verified:false, checks:elements.validation.at(-1)?.length,
      requirements:elements.observed.length};
    assert.equal(elements.request,job.prompt);
    assert(elements.summary.includes(report.base) && elements.summary.includes(report.preview));
    assert(elements.changes && elements.observed.length);
    for (const kind of ['investigate','code']) {
      const hashes = elements.sources[kind].map(source=>sha(source));
      assert(hashes.length);
      assert.deepEqual(hashes,job.events.filter(e=>e.kind===kind).map(e=>e.payload.code_sha256));
      report.timeline[kind] = hashes;
    }
    assert.equal(report.timeline.checks,Object.keys(job.candidate.checks).length);
    assert(elements.validation.at(-1).every(s=>s.endsWith('· 통과')));
    report.timeline.verified=true;
  } finally {
    await evaluate("location.hash='#studio'");
    await wait('!!'+node('.studio-main'),'return to studio');
  }
}

async function exercise(spec, report, folder) {
  let initial = await head();
  pin(initial);
  if (spec.requires) {
    const prerequisite = record.reports.find(item=>item.id===spec.requires);
    if (!prerequisite?.approved || !prerequisite.reopened || prerequisite.committed!==initial.ifc_sha256 ||
        prerequisite.finalHead!==initial.revision || !prerequisite.originalUnchanged) {
      report.status=report.outcome='skip_dependency';
      console.log(spec.id,'skip_dependency',spec.requires);
      return;
    }
  }
  await reload(initial.revision);
  await confirmTarget(initial);
  const status = await data('/api/agent/status');
  assert(status.enabled && status.models?.review && status.models?.design);
  report.configured = status.models;
  if (spec.import) {
    last = null;
    initial = await importFile(spec.import, initial);
    report.imported = initial.ifc_sha256;
    await shot(folder,'import');
  }
  report.baseRevision = initial.revision;
  report.base = await download(folder,'base');
  assert.equal(report.base, initial.ifc_sha256);
  await write(join(folder,'base.json'),initial);
  const selected = !spec.select || spec.select === 'none' ? null : spec.select === 'last' ? last : spec.select;
  if (spec.select === 'last') assert(selected, 'No unambiguous object in the last approved change');
  if (selected) assert(initial.objects.some(o=>o.id===selected), 'Selection is missing from the current revision');
  report.selected = selected;
  await set(picker, selected ?? '');
  await set('#prompt', spec.request);
  await shot(folder,'request');
  const submit = node('button[aria-label="설계 요청 보내기"]');
  await wait('!' + submit + '.disabled', 'submit');
  await confirmTarget(initial);
  const before = query('SELECT COALESCE(MAX(rowid),0) AS last FROM jobs').last;
  await evaluate(submit + '.click()');
  const row = await until(() => query('SELECT id FROM jobs WHERE rowid>? AND session_id=? ORDER BY rowid LIMIT 1', before, session),
    'new job in scratch DB', 15000);
  const id = report.jobId = row.id;
  assert.match(id,/^[a-f0-9]{32}$/);
  report.submitted = true;
  console.log(spec.id,'submitted',id,'revision',initial.revision);
  await save();
  const article = '.chat-job[data-job="' + id + '"]';
  await wait('!!' + node(article), 'submitted job in chat');
  const job = await until(async () => {
    const state = query('SELECT status FROM jobs WHERE id=?', id);
    if (['running','queued'].includes(state.status)) return false;
    return data('/api/jobs/' + id);
  }, 'terminal status', 720000);
  const { session_id: ignored, ...publicJob } = job;
  await write(join(folder, 'job.json'), publicJob);
  assert.equal(job.id, id);
  assert.equal(job.mode, 'agent');
  assert.equal(job.project_id, initial.id);
  assert.equal(job.base_revision, initial.revision);
  assert.equal(job.prompt, spec.request);
  assert.equal(job.selected_object_id, selected);
  assert.equal(query('SELECT base_sha256 FROM ifc_jobs WHERE job_id=?',id).base_sha256,report.base);
  const events = kind => job.events.filter(e=>e.kind===kind).map(e=>e.payload);
  const final = events('verdict').at(-1) ?? events('finish').at(-1);
  report.status = job.status;
  report.agentStatus = job.agent_result_status ?? final?.status;
  report.error = job.error;
  report.modelCalls = job.model_calls;
  report.roles = job.events.filter(e => e.kind==='model').map(e => ({
    role:e.role, model:e.model, digest:e.payload?.digest, stage:e.payload?.stage,
    ms:e.duration_ms, tokensPerSecond:e.payload?.tokens_per_second, vramBytes:e.payload?.vram_bytes,
  }));
  report.codeHashes = events('code').map(e=>e.code_sha256);
  report.executions = events('execution').map(e=>({id:e.job_id,status:e.status,ms:e.duration_ms,validation:e.verification?.status}));
  report.validation = events('validation');
  report.contractHash = job.contract?.sha256;
  console.log(spec.id, report.status, report.agentStatus, report.executions.length);
  for (const parent of [workspace, join(runtime,'autonomous')]) {
    const path = join(parent,'web-jobs',id,'result.json');
    const bytes = await readFile(path).catch(e => { if (e.code !== 'ENOENT') throw e; });
    if (!bytes) continue;
    const run = JSON.parse(bytes);
    assert.equal(run.job_id,id);
    assert.equal(run.request,spec.request);
    assert.equal(run.input_sha256, report.base);
    await writeFile(join(folder,'agent-result.json'),bytes);
    report.agentRecord = { path:relative(root,path),sha256:sha(bytes),ms:run.duration_ms };
    break;
  }
  const c = job.candidate;
  if (!c) {
    report.outcome = 'no_candidate';
    await wait(`!!${node(article+' .job-guidance, '+article+' .error-text')}`, 'feedback', 5000).catch(()=>{});
    report.visibleResult = await evaluate(node(article)+'.innerText');
    await shot(folder,'outcome');
    assert.notEqual(job.status,'completed','Completed with no candidate');
    return;
  }
  report.candidateId = c.id;
  report.candidateStatus = c.status;
  assert(['pending','draft'].includes(c.status) && c.authorized);
  assert.match(c.id,/^[a-f0-9]{32}$/);
  assert.equal(c.base_sha256,report.base);
  const candidateRow = query('SELECT job_id,runner_id,checker_id,sha256,approved_revision FROM ifc_candidates WHERE id=?',c.id);
  assert.equal(candidateRow.job_id,id);
  assert.equal(candidateRow.sha256,c.sha256);
  assert.equal(candidateRow.approved_revision,null);
  assert.notEqual(candidateRow.runner_id,candidateRow.checker_id);
  await click(article,'미리보기');
  await wait(`${node('.candidate-summary')}?.dataset.candidate===${q(c.id)}`,'preview');
  const preview = await data('/api/agent/candidates/' + c.id);
  await write(join(folder,'preview.json'),preview);
  report.preview = preview.ifc_sha256;
  assert.equal(report.preview,c.sha256);
  assert.notEqual(report.preview,report.base);
  assert.equal(report.contractHash ?? null,c.versions.contract ?? null);
  assert.equal(preview.contract_sha256 ?? null,c.versions.contract ?? null);
  await confirmTarget(initial);
  const geometry = compare(initial, preview);
  report.geometry = geometry;
  const target = geometry.added[0] ?? geometry.changed[0] ?? preview.objects.find(o => o.id === selected)?.id ?? preview.objects[0]?.id;
  if (target) await set(picker,target);
  const draws = await evaluate('window.studioDrawCount');
  await evaluate(node('button[aria-label="도면 전체 맞춤"]')+'.click()');
  await wait('window.studioDrawCount>'+draws,'preview WebGL draw');
  report.draws = await evaluate('window.studioDrawCount') - draws;
  report.visibleResult = await evaluate(node(article)+'.innerText');
  report.previewDetails = await evaluate(node('.candidate-summary')+'.innerText');
  report.warnings = await evaluate("[...document.querySelectorAll('.feedback-warning')].map(el=>el.textContent)");
  await shot(folder,'preview');
  report.previewed = true;
  if (c.status === 'draft') {
    report.outcome='draft';
    report.draftLocked = await evaluate(`![...document.querySelectorAll('.plan-panel button, .studio-heading button')]
      .some(b => !b.disabled && b.textContent.includes('승인'))`);
    assert(report.draftLocked, 'Draft offers approval');
    assert(!await evaluate('!!'+node('.studio-heading a[download]')), 'Draft offers download');
    await verifyDraft(initial, report, c);
    await timeline(report, job, folder);
    return;
  }
  report.outcome = 'pending';
  assert.equal(await download(folder,'preview'),report.preview);
  const validation = final?.validation ?? report.validation.at(-1);
  report.verifier = validation?.checker_job_id;
  assert.equal(job.status,'completed');
  assert.equal(report.agentStatus,'passed');
  assert(job.model_calls.design>0 && job.model_calls.review>0 && report.codeHashes.length);
  assert(report.executions.some(e=>e.id===candidateRow.runner_id && e.status==='succeeded'));
  assert.equal(validation?.passed,true);
  assert.equal(validation.checker_job_id,candidateRow.checker_id);
  assert.equal(validation.input_sha256, report.base);
  assert.equal(validation.candidate_sha256, c.sha256);
  assert.deepEqual(validation.checks,c.checks);
  assert(Object.keys(c.checks).length && Object.values(c.checks).every(v=>v===true));
  assert.deepEqual(validation.unverified,[]);
  if (spec.approve !== true) return;
  await confirmTarget(initial);
  await click('.plan-panel','승인 및 저장');
  await ready(initial.revision+1);
  const saved=await head();
  report.committed = saved.ifc_sha256;
  assert.equal(saved.revision,initial.revision+1);
  assert.equal(saved.ifc_sha256,report.preview);
  assert.equal(query("SELECT approved_revision FROM ifc_candidates WHERE id=? AND status='approved'",c.id)?.approved_revision,saved.revision);
  report.approved = true;
  // Chrome's JSON copy already normalizes -0. Match that representation on both sides.
  assert.deepEqual(JSON.parse(q(saved.objects)),JSON.parse(q(preview.objects)));
  pin(saved);
  report.outcome = 'approved';
  const change = geometry.added.length ? geometry.added : geometry.changed;
  last = change.length===1 ? change[0] : null;
  await reload(saved.revision);
  await confirmTarget(saved);
  if (target) await set(picker,target);
  assert.deepEqual((await head()).objects,saved.objects);
  report.downloaded = await download(folder,'committed');
  assert.equal(report.downloaded,report.preview);
  await shot(folder,'reopened');
  report.reopened = true;
  await timeline(report, job, folder);
}

try {
  const initial = await head();
  pin(initial);
  record.initialRevision = initial.revision;
  record.initialSHA256 = initial.ifc_sha256;
  browser = await startBrowser(out, origin);
  await browser.send('Page.addScriptToEvaluateOnNewDocument',{source:`(() => {
    window.testPageID = crypto.randomUUID();
    window.studioDrawCount = 0;
    const gl=WebGL2RenderingContext.prototype, draw=gl.drawElements;
    gl.drawElements=function(mode,...args) {
      const result=draw.call(this,mode,...args);
      if(mode===this.TRIANGLES && this.canvas.closest('.studio-main') && !this.getParameter(this.DRAW_FRAMEBUFFER_BINDING))
        window.studioDrawCount++;
      return result;
    };
  })()`});
  await browser.send('Page.navigate',{url:origin+'/#studio'});
  await ready(initial.revision);
  session = await evaluate("sessionStorage.getItem('neurobuild-session')");
  await confirmTarget(initial);
  record.scratchHeartbeat = true;
  record.broker = (await data('/api/sandbox/status')).status;
  assert.equal(record.broker,'ready');
  for (const spec of cases) {
    const folder = join(out, spec.id);
    await mkdir(folder);
    const report = {id:spec.id,request:spec.request,select:spec.select,requires:spec.requires,approveRequested:spec.approve===true,
      started:now(),submitted:false,previewed:false,approved:false,reopened:false};
    record.reports.push(report);
    const exceptionCount=browser.exceptions.length, blocked=browser.blocked.length;
    await save();
    try {
      await exercise(spec, report, folder);
    } catch(error) {
      report.testError = String(error.stack);
      console.error(spec.id, report.testError);
      await shot(folder,'failure').catch(()=>{});
    }
    report.exceptions = browser.exceptions.slice(exceptionCount);
    report.blocked = browser.blocked.length - blocked;
    try {
      const current = await head();
      report.finalHead = current.revision;
      report.finalHash = current.ifc_sha256;
      report.originalUnchanged = [...pinned].every(([rev,digest]) => localSHA(rev)===digest);
      assert(report.originalUnchanged, 'Historical revision changed');
      if (report.baseRevision) {
        assert.equal(report.finalHead,report.baseRevision + Number(report.approved));
        assert.equal(report.finalHash,report.approved ? report.preview : report.base);
      }
    } catch(error) {
      report.integrityError = String(error.stack);
    }
    report.finished = now();
    await write(join(folder,'result.json'),report);
    await save();
    if (report.integrityError) throw Error(report.integrityError);
  }
} catch(error) {
  record.aborted = String(error.stack);
  throw error;
} finally {
  db.close();
  if (browser) {
    await browser.send('Browser.close').catch(()=>{});
    browser.close();
  }
  record.finished = now();
  record.approvals = record.reports.filter(r=>r.approved).length;
  record.drafts = record.reports.filter(r=>r.candidateStatus==='draft').length;
  record.noCandidates = record.reports.filter(r=>r.outcome==='no_candidate').length;
  record.skipped = record.reports.filter(r=>r.outcome==='skip_dependency').length;
  record.testErrors = record.reports.filter(r=>r.testError || r.integrityError || r.exceptions.length || r.blocked).length;
  await save();
  console.log('Approvals',record.approvals,'drafts',record.drafts,'no candidates',record.noCandidates,'browser test errors',record.testErrors);
  if (record.testErrors || record.aborted) process.exitCode=1;
}
