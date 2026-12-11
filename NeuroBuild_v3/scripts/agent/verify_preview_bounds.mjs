// Pass the two recorded job IDs (roof, then slab). This only checks display warnings.
import assert from 'node:assert/strict';
import { createHash, randomUUID } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { potentialOverlaps } from '../../frontend/src/previewBounds.ts';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const work = join(root, 'runtime/autonomous');
const sha = async path => createHash('sha256').update(await readFile(path)).digest('hex');
const results = [];
const ids = process.argv.slice(2);
assert.equal(ids.length, 2);
for (const [index, jobId] of ids.entries()) {
  assert.match(jobId, /^[a-f0-9]{32}$/);
  const result = JSON.parse(await readFile(join(work, 'web-jobs', jobId, 'result.json'), 'utf8'));
  assert.equal(result.job_id, jobId);
  assert.equal(result.status, 'passed');
  assert.equal(result.validation.passed, true);
  assert.equal(result.candidate_sha256, result.validation.candidate_sha256);
  const runIds = [result.runner.job_id, result.validation.checker_job_id];
  assert.notEqual(runIds[0], runIds[1]);
  for (const id of runIds) {
    assert.match(id, /^[a-f0-9-]{36}$/);
    assert.equal(await sha(join(root, 'runtime/sandbox/runs', id, 'candidate.ifc')), result.candidate_sha256);
  }
  const scene = join(root, 'runtime/sandbox/runs', runIds[0], 'scene.json');
  const {objects} = JSON.parse(await readFile(scene, 'utf8'));
  const warning = potentialOverlaps(objects, result.validation.measurements);
  assert.equal(warning?.count ?? 0, index);
  results.push({ jobId, candidate: result.candidate_sha256, scene: await sha(scene), warning });
}
const report = join(work, 'bounds-' + randomUUID() + '.json');
await writeFile(report, JSON.stringify({
  passed: true, mode: 'display-only', source: await sha(join(root, 'frontend/src/previewBounds.ts')), results,
}, null, 2), { flag: 'wx' });
console.log(report, results);
