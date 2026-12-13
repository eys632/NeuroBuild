// The viewer consumes finalized evaluation records. All output stays below experiment15.
import assert from 'node:assert/strict'
import {lstat,mkdir,readFile,realpath,writeFile} from 'node:fs/promises'
import {join} from 'node:path'
import {build} from '../../../frontend/node_modules/esbuild/lib/main.js'
import {load,root,lab,sha} from './records.mjs'
import {check} from './check.mjs'

const args=process.argv.slice(2)
assert(args.every(a=>['--archive-test','--html-only','--verify'].includes(a)))
const verify=args.includes('--verify')
const archive=args.includes('--archive-test')
const folder=join(lab,archive?'viewer-test':'viewer')
const entry='index.html'
const data=await load(archive)
const sources=import.meta.dirname
const [bundle,template,styles,extra]=await Promise.all([
  build({entryPoints:[join(sources,'app.js')],nodePaths:[join(root,'frontend/node_modules')],
    format:'iife',bundle:true,write:false,minify:true,legalComments:'inline'}),
  readFile(join(sources,'index.html'),'utf8'),
  readFile(join(sources,'../../minimal13/viewer/style.css'),'utf8'),
  Promise.all(['../../minimal14/viewer/style.css','style.css'].map(k=>readFile(join(sources,k),'utf8'))).then(parts=>parts.join('\n')),
])
const html=template
  .replace('/* STYLE */',()=>styles+extra)
  .replace('<!-- BUNDLE -->',()=>bundle.outputFiles[0].text.replace(/<\/script/gi,'<\\/script'))
  .replace('<!-- DATA -->',()=>JSON.stringify(data).replaceAll('<','\\u003c'))
assert.equal(await realpath(lab),lab)
await mkdir(folder,{recursive:true})
assert.equal(await realpath(folder),folder)
const save=async (name,body)=>{
  const path=join(folder,name)
  const existing=await lstat(path).catch(err=>{if(err.code!=='ENOENT')throw err})
  assert(!existing||(existing.isFile() && existing.nlink===1))
  if (verify) {
    assert(existing,'Required viewer artifact missing '+name)
    // GPU rasterization need not be bit-identical. Check page, tables and DOM outcomes.
    if (name.endsWith('.png')) return
    assert((await readFile(path)).equals(Buffer.from(body)), 'Different viewer artifact '+name)
    return
  }
  if (existing && !archive) {
    assert((await readFile(path)).equals(Buffer.from(body)), 'Refusing to change existing experiment artifact '+name)
    return
  }
  await writeFile(path,body,{flag:archive?'w':'wx'})
}
const record=f=>({ifc:f.hash,scene:f.sceneHash,objects:f.items.length})
const runs=data.runs.map(r=>({key:r.key,job_id:r.jobId,verdict:r.submission,
  baseline:r.source,selected:r.selection,normal_met:r.normalMet,false_normal:r.falseNormal,attempts:r.attempts.map(t=>({n:t.n,status:t.status,score:t.score,reviews:t.review.length,scene:t.frame&&record(t.frame)}))}))
const manifest={archive,frozen_sha256:data.lock,summary_sha256:data.hashes,reviews:data.joined,expected:data.expected,completed:runs.length,index_sha256:sha(html),
  candidates:runs.flatMap(r=>r.attempts).filter(t=>t.scene).length,bases:Object.fromEntries(Object.entries(data.bases).map(([k,v])=>[k,record(v)])),runs}
await save(entry,html)
await save('manifest.json',JSON.stringify(manifest,null,2))
console.log(archive?'Archive UI test · study 14':'Experiment 15',manifest.completed,'/',manifest.expected,
  'runs,',manifest.candidates,'candidate scenes,',join(folder,entry))
if (!args.includes('--html-only')) {
  // Compare with the serialized publication, where JSON normalizes signed zero.
  const result=await check(JSON.parse(JSON.stringify(data)),join(folder,entry),save)
  await save('check.json',JSON.stringify({...result,index_sha256:sha(html)},null,2))
  console.log('Local browser check',JSON.stringify(result))
}
