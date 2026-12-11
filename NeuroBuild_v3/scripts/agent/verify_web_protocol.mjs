// One browser, scratch DB and server per request. No prompt rewriting or CLI rubric injection.
import assert from 'node:assert/strict';
import { spawn, execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { startBrowser, until, api } from '../sandbox/loopback_browser.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../..');
const python = join(root, '.venv/Scripts/python.exe');
const host = join(here, 'web_protocol_host.py');
const parent = join(root, 'runtime/web-reassessment');
const negative = process.argv[2] === '--negative';
const protocolFile = join(here, negative ? 'web_negative.json' : 'web_protocol.json');
const text = await readFile(protocolFile);
const protocol = JSON.parse(text);
const q = JSON.stringify;
const sha = data => createHash('sha256').update(data).digest('hex');
const write = (file, data) => writeFile(file, q(data, null, 2));
const [mode, ...subset] = process.argv.slice(2);
assert(['--baseline', '--current','--negative'].includes(mode), 'Choose a trial type followed by optional case IDs');
const ids = subset.length ? subset : Object.keys(protocol.cases);
assert(ids.every(id => Object.hasOwn(protocol.cases, id)) && ids.length === new Set(ids).size);
const reference = join(parent, 'baseline-31c10e3/studio.sqlite3');
const original = sha(await readFile(reference));
const work = await mkdtemp(join(parent, 'protocol-'));
const command = ['-I', '-B', '-X', 'utf8', host, work];
console.log('Browser evidence', work);
await writeFile(join(work, 'protocol.json'), text);
const started = new Date().toISOString();
const record = { mode, started, ids, frozenSHA256: sha(text), originalReference: original, hashes: {}, reports: [] };
await mkdir(join(work, 'harness'));
for (const src of [host, fileURLToPath(import.meta.url), join(here, '../sandbox/loopback_browser.mjs')]) {
  const bytes = await readFile(src);
  record.hashes[src] = sha(bytes);
  await writeFile(join(work, 'harness', basename(src)), bytes);
}
const save = () => write(join(work, 'trial.json'), record);
await save();
execFileSync(python, [...command, negative ? 'current' : mode.slice(2)], { cwd: work, windowsHide: true });

// Independent screen-side sanity checks on guest-generated meshes. Never parse IFC here.
const near = (x,y) => Math.abs(x-y) <= protocol.tolerance_m;
const equal = (v,w) => v.length === w.length && v.every((x,i)=>near(x,w[i]));
const pos = o => [o.x,o.y,o.z];
const size = o => [o.width,o.depth,o.height];
const distance = (a,b) => Math.hypot(a[0]-b[0],a[1]-b[1]);
const bounds = o => [o.x-o.width/2,o.y-o.depth/2,o.x+o.width/2,o.y+o.depth/2];
function overlaps(a,b) {
  const x = bounds(a), y = bounds(b);
  return [0,1].every(i=>Math.min(x[i+2],y[i+2])-Math.max(x[i],y[i])>0.01) &&
    Math.min(a.z+a.height,b.z+b.height)-Math.max(a.z,b.z)>0.01;
}
function cap(o, z) {
  const { vertices: v, indices } = o.mesh;
  const points = new Map();
  let area = 0;
  for (let i=0;i<indices.length;i+=3) {
    const tri = indices.slice(i,i+3).map(k=>v.slice(3*k,3*k+3));
    if (!tri.every(p=>Math.abs(p[2]-z)<1e-5)) continue;
    for (const p of tri) points.set(q(p.slice(0,2)),p.slice(0,2));
    const [a,b,c] = tri;
    area += Math.abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))/2;
  }
  return { area, points:[...points.values()].sort((a,b)=>a[0]-b[0] || a[1]-b[1]) };
}
function triangle(o, want) {
  const low = cap(o,0), high = cap(o,o.height);
  if (low.points.length!==3 || !near(low.area, want[0]*want[1]/2) ||
      !near(high.area,low.area) || q(high.points)!==q(low.points)) return false;
  const [a,b,c] = low.points;
  const leg = Math.hypot(want[0]/2,want[1]);
  return near(o.height,want[2]) && equal([distance(a,b),distance(b,c),distance(c,a)].sort((x,y)=>x-y),
    [leg,leg,want[0]].sort((x,y)=>x-y));
}
function measure(spec, initial, objects, changes) {
  const old = new Map(initial.map(o=>[o.id,o]));
  const fresh = objects.filter(o=>!old.has(o.id)).sort((a,b)=>a.x-b.x);
  const moved = objects.filter(o=>old.has(o.id) && !equal(pos(old.get(o.id)),pos(o)));
  const checks = {
    preserved: initial.every(o=>objects.some(x=>x.id===o.id && equal(size(x),size(o)) &&
      (o.id===spec.selected || equal(pos(x),pos(o))))),
    allMeshes: objects.every(o=>o.mesh?.vertices.length && o.mesh?.indices.length),
  };
  const measurements = { added: fresh.map(o=>({id:o.id,name:o.name,kind:o.kind,pos:pos(o),size:size(o)})),
    moved: moved.map(o=>({id:o.id,delta:pos(o).map((v,i)=>v-pos(old.get(o.id))[i])})) };
  if (spec.check==='move') {
    checks.target = fresh.length===0 && moved.length===1 && moved[0].id===spec.selected &&
      equal(measurements.moved[0].delta,spec.delta);
  } else if (spec.check==='bounds') {
    const added = fresh[0];
    const [x0,y0,x1,y1]=spec.bounds;
    checks.extent = fresh.length===1 && equal(bounds(added),spec.bounds) &&
      near(added.z,spec.bottom) && added.height>0;
    checks.ifcClass = changes?.new_objects?.some(o=>o.guid===added?.id && o.ifc_class===spec.ifc_class) === true;
    if (checks.allMeshes && checks.extent) measurements.bottomArea = cap(added,0).area;
    checks.fullBottom = near(measurements.bottomArea,(x1-x0)*(y1-y0));
  } else {
    checks.interior = fresh.every(o=>o.kind==='furniture' && near(o.z,0) &&
      Math.abs(o.x)+o.width/2<=5.83 && Math.abs(o.y)+o.depth/2<=3.83 &&
      o.height<=2.81 && objects.every(b=>b===o || !overlaps(o,b)));
    if (spec.check==='triangle') checks.shape = fresh.length===1 && checks.allMeshes && triangle(fresh[0],spec.size);
    if (spec.check==='row') checks.row = fresh.length===spec.count && fresh.every((o,i)=>
      equal(size(o),spec.size) && near(o.y,fresh[0].y) && (!i || near(bounds(o)[0]-bounds(fresh[i-1])[2],spec.gap)));
    if (spec.check==='mixed') checks.distinct = fresh.length===2 && spec.sizes.every(s=>fresh.some(o=>equal(size(o),s)));
  }
  return { checks, measurements, passed: Object.values(checks).every(v=>v===true) };
}

for (const id of ids) {
  const spec = protocol.cases[id];
  const folder = join(work, id);
  await mkdir(folder);
  const report = { id, request:spec.request, selected:spec.selected, started:new Date().toISOString(),
    submitted:false, previewed:false, approved:false, reopened:false, passed:false };
  record.reports.push(report);
  await save();
  let output = '', browser, origin;
  const server = spawn(python, [...command,id], { cwd:work, windowsHide:true });
  server.stdout.on('data', buf=>{output+=buf.toString()});
  server.stderr.on('data', buf=>{output+=buf.toString()});
  const ended = new Promise(done=>server.once('exit', done));
  const shot = async label => {
    const capture = await browser.send('Page.captureScreenshot',{format:'png'});
    await writeFile(join(folder,label+'.png'),Buffer.from(capture.data,'base64'));
  };
  const head = () => api(origin,'/api/projects/demo');
  try {
    const [,port] = await until(()=>{
      assert.equal(server.exitCode,null,output.slice(-1000));
      return output.match(/VIEWER_CHECK_PORT=(\d+)/);
    }, 'isolated application', 60000);
    origin = 'http://127.0.0.1:'+port;
    await until(()=>api(origin,'/api/health').catch(()=>null),'server');
    const state = await api(origin,'/api/agent/status');
    report.configured = state.models;
    assert(state.enabled && state.models.design===protocol.model && state.models.review===protocol.model);
    const initial = await head();
    assert.equal(initial.revision,1);
    assert.equal(initial.ifc_sha256,protocol.sha256);
    assert.deepEqual(await api(origin,'/api/jobs'),[]);
    if (spec.selected) assert(initial.objects.some(o=>o.id===spec.selected));
    browser = await startBrowser(folder,origin);
    const { send, evaluate } = browser;
    const wait = (js,label)=>until(()=>evaluate(js),label);
    const sel = css=>`document.querySelector(${q(css)})`;
    const click = async (scope,label)=>{
      const target = `[...document.querySelectorAll(${q(scope+' button')})].find(b=>!b.disabled && b.textContent.trim()===${q(label)})`;
      await wait('!!'+target,label);
      await evaluate(`(${target}).click()`);
    };
    const set = async (css,val)=>{
      const node = sel(css);
      await wait(`!!${node} && !${node}.disabled`,css);
      await evaluate(`(()=>{const el=${node};Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el),'value').set.call(el,${q(val)});
        el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}));})()`);
      await wait(`${node}.value===${q(val)}`,css);
    };
    const download = async label=>{
      const result = await evaluate(`(async()=>{
        const response=await fetch(document.querySelector('.studio-heading a[download]').href);
        if(!response.ok || !response.headers.get('content-disposition')?.includes('attachment')) return null;
        const bytes=new Uint8Array(await response.arrayBuffer()); let data='';
        for(let i=0;i<bytes.length;i+=16384)data+=String.fromCharCode(...bytes.subarray(i,i+16384));
        return btoa(data);
      })()`);
      assert(result);
      const data=Buffer.from(result,'base64');
      await writeFile(join(folder,label+'.ifc'),data);
      return sha(data);
    };
    const projectReady = n=>wait(`${sel('.title-row .revision-tag')}?.textContent==='REV 0${n}' &&
      !!${sel('.nb-viewer-canvas canvas')} && window.studioDrawCount>0`,'Revision '+n);
    await send('Page.addScriptToEvaluateOnNewDocument',{source:`(()=>{
      const gl=WebGL2RenderingContext.prototype,draw=gl.drawElements;
      window.studioDrawCount=0;
      gl.drawElements=function(mode,...args){
        const result=draw.call(this,mode,...args);
        if(mode===this.TRIANGLES && this.canvas.closest('.studio-main') && !this.getParameter(this.DRAW_FRAMEBUFFER_BINDING))
          window.studioDrawCount++;
        return result;
      };
    })()`});
    await send('Page.navigate',{url:origin+'/#studio'});
    await projectReady(1);
    await wait(`${sel('[aria-label="AI 실행 모드"]')}?.value==='agent'`,'IFC agent');
    report.base = await download('base');
    assert.equal(report.base,protocol.sha256);
    const picker = '.nb-viewer-footer select';
    if (spec.selected) await set(picker,spec.selected);
    await set('#prompt',spec.request);
    await shot('request');
    const submit=sel('button[aria-label="설계 요청 보내기"]');
    await wait('!'+submit+'.disabled','submit');
    await evaluate(submit+'.click()');
    report.submitted=true;
    const jobId = report.jobId = await wait(`${sel('.chat-job')}?.dataset.job`,'job');
    assert.match(jobId,/^[a-f0-9]{32}$/);
    console.log(id,'submitted',jobId);
    await save();
    const job = await until(async()=>{
      const data=await evaluate(`fetch('/api/jobs/${jobId}').then(r=>r.json())`);
      assert.equal(data.mode,'agent');
      return ['running','queued'].includes(data.status) ? false : data;
    },'terminal status',720000);
    await write(join(folder,'job.json'),job);
    assert.equal(job.base_revision,1);
    assert.equal(job.prompt,spec.request);
    assert.equal(job.selected_object_id,spec.selected);
    const events = kind=>job.events.filter(e=>e.kind===kind).map(e=>e.payload);
    const final = events('verdict').at(-1) ?? events('finish').at(-1);
    report.status=job.status;
    report.agentStatus=job.agent_result_status ?? final?.status;
    report.error=job.error;
    report.modelCalls=job.model_calls;
    report.roles=job.events.filter(e=>e.kind==='model').map(e=>({role:e.role,model:e.model,digest:e.payload.digest,
      stage:e.payload.stage,ms:e.duration_ms,tokensPerSecond:e.payload.tokens_per_second,vramBytes:e.payload.vram_bytes}));
    report.codeHashes=events('code').map(e=>e.code_sha256);
    report.executions=events('execution').map(e=>({id:e.job_id,status:e.status,ms:e.duration_ms,validation:e.verification?.status}));
    report.validation=events('validation').map(e=>({passed:e.passed,id:e.checker_job_id,checks:e.checks,
      unverified:e.unverified,error:e.evaluation_error}));
    report.contractHash=job.contract?.sha256;
    console.log(id,report.status,report.agentStatus,report.executions.length);
    if (job.status!=='completed') {
      assert(!job.candidate);
      await until(()=>evaluate(`!!${sel('.chat-job .error-text, .chat-job .job-guidance')}`),'visible failure',5000).catch(()=>{});
      report.guidance=await evaluate("document.querySelector('.job-guidance')?.textContent");
      report.visibleResult=await evaluate("document.querySelector('.chat-job').innerText");
      await shot('outcome');
      if (negative) {
        assert(spec.expected.includes(report.agentStatus),report.agentStatus);
        assert(job.status==='failed' && report.visibleResult && !report.candidateId);
        assert.equal(await evaluate("!!document.querySelector('.job-guidance')"),true);
        assert(!spec.beforeCode || !report.codeHashes.length);
        report.safeRejection=true;
      }
      await click('.chat-job','협업 기록');
      await wait("!!document.querySelector('.event-body')",'collaboration');
      await shot('events');
      continue;
    }
    assert(!negative, 'An unverifiable request reached candidate publication');
    assert(job.candidate?.authorized && job.candidate.status==='pending');
    assert(report.codeHashes.length && job.model_calls.design>0 && job.model_calls.review>0);
    assert(report.roles.every(e=>e.model===protocol.model && !!e.digest));
    const v=final?.validation ?? events('validation').at(-1);
    assert(v.passed===true && v.checker_job_id && v.checker_job_id!==report.executions.at(-1).id);
    assert.equal(v.input_sha256,protocol.sha256);
    assert.equal(v.candidate_sha256,job.candidate.sha256);
    assert.deepEqual(v.checks,job.candidate.checks);
    assert(Object.keys(v.checks).length && Object.values(v.checks).every(x=>x===true));
    await click('.chat-job','IFC 후보 미리보기');
    await wait(`${sel('.candidate-summary')}?.dataset.candidate===${q(job.candidate.id)}`,'preview');
    const candidate=await evaluate(`fetch('/api/agent/candidates/'+${q(job.candidate.id)}).then(r=>r.json())`);
    report.candidateId=job.candidate.id;
    report.verifier=v.checker_job_id;
    assert.equal(candidate.contract_sha256 ?? undefined,job.candidate.versions.contract);
    assert.equal(report.contractHash,job.candidate.versions.contract);
    if (report.contractHash) {
      assert.equal(v.contract_sha256,report.contractHash);
      report.brief=await evaluate("document.querySelector('.candidate-summary .contract-brief')?.innerText");
      assert(report.brief);
    }
    report.preview=await download('preview');
    assert.equal(report.preview,candidate.ifc_sha256);
    assert.equal(report.preview,job.candidate.sha256);
    assert.notEqual(report.preview,report.base);
    assert.equal((await head()).ifc_sha256,report.base);
    report.geometry=measure(spec,initial.objects,candidate.objects,job.candidate.changes);
    report.previewed=true;
    const target=spec.selected ?? report.geometry.measurements.added[0]?.id;
    if (target) await set(picker,target);
    report.warnings=await evaluate("[...document.querySelectorAll('.feedback-warning')].map(e=>e.textContent)");
    report.assumptions=await evaluate("document.querySelector('.candidate-summary .contract-assumptions')?.textContent");
    if (job.contract?.assumptions?.length) assert(report.assumptions);
    await evaluate(`${sel('.candidate-summary > .event-details > summary')}.click()`);
    const checks=await evaluate(`JSON.parse(${sel('.candidate-summary > .event-details > pre')}.textContent)`);
    assert.deepEqual(checks.검사,v.checks);
    assert.equal(checks.검증기.contract,report.contractHash);
    const draws=await evaluate('window.studioDrawCount');
    await evaluate(`${sel('button[aria-label="도면 전체 맞춤"]')}.click()`);
    await wait('window.studioDrawCount>'+draws,'preview draws');
    await shot('preview');
    if (!report.geometry.passed) {
      report.error='Additional independent scene check failed. No approval sent.';
      continue;
    }
    await click('.plan-panel','승인 및 저장');
    await projectReady(2);
    const saved=await head();
    report.committed=saved.ifc_sha256;
    assert.equal(report.committed,report.preview);
    assert.deepEqual(saved.objects,candidate.objects);
    report.approved=true;
    await send('Page.reload',{ignoreCache:true});
    await projectReady(2);
    if (target) await set(picker,target);
    const restored=await head();
    assert.deepEqual(restored.objects,saved.objects);
    report.downloaded=await download('committed');
    assert.equal(report.downloaded,report.preview);
    assert.equal((await api(origin,'/api/projects/demo/revisions/2')).ifc_sha256,report.preview);
    await shot('reopened');
    report.reopened=true;
    // Exercise the same upload action a user takes in Studio with the exact downloaded bytes.
    const { root: doc }=await send('DOM.getDocument');
    const { nodeId }=await send('DOM.querySelector',{nodeId:doc.nodeId,selector:'.studio-heading input[type=file]'});
    assert(nodeId>0);
    await send('DOM.setFileInputFiles',{nodeId, files:[join(folder,'committed.ifc')]});
    await projectReady(3);
    const imported=await head();
    assert.equal(imported.revision,3);
    assert.equal(imported.ifc_sha256,report.preview);
    assert.deepEqual(imported.objects,saved.objects);
    assert.equal((await api(origin,'/api/projects/demo/revisions/2')).ifc_sha256,report.preview);
    report.reimported=await download('reimported');
    assert.equal(report.reimported,report.preview);
    await shot('reimported');
    report.passed=true;
  } catch(err) {
    report.testError=String(err.stack);
    console.error(id,report.testError);
    if (browser) await shot('failure').catch(()=>{});
  } finally {
    if (origin) {
      const old=await api(origin,'/api/projects/demo/revisions/1').catch(()=>null);
      const current=await head().catch(()=>null);
      report.originalUnchanged=old?.ifc_sha256===protocol.sha256;
      report.finalHead=current?.revision;
      if (!report.originalUnchanged || current?.revision!==(report.reimported?3:report.approved?2:1)) report.passed=false;
    }
    if (browser) {
      report.exceptions=browser.exceptions;
      report.blocked=browser.blocked.length;
      if(report.exceptions.length || report.blocked) report.passed=false;
      await browser.send('Browser.close').catch(()=>{});
      browser.close();
    }
    if(server.exitCode===null) server.stdin.end('stop\n');
    const timeout=AbortSignal.timeout(10000);
    await Promise.race([ended,new Promise(done=>timeout.addEventListener('abort',done,{once:true}))]);
    if(server.exitCode===null)server.kill();
    await writeFile(join(folder,'server.log'),output);
    report.finished=new Date().toISOString();
    record.referenceUnchanged=sha(await readFile(reference))===original;
    await write(join(folder,'result.json'),report);
    await save();
    assert(record.referenceUnchanged);
  }
}
record.finished=new Date().toISOString();
if (negative) {
  const rejected=record.reports.filter(r=>r.safeRejection && r.originalUnchanged && !r.testError &&
    r.finalHead===1 && !r.approved && !r.exceptions?.length && !r.blocked).length;
  record.safeRejections=rejected;
  await save();
  console.log('Safe rejection',rejected,'/',ids.length,work);
  process.exit(rejected===ids.length?0:1);
}
record.passed=record.reports.filter(r=>r.passed).length;
await save();
console.log('End-to-end',record.passed,'/',ids.length,work);
if(record.passed!==ids.length) process.exitCode=1;
