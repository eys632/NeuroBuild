// The viewer consumes finalized evaluation records. All output stays below experiment13.
import assert from 'node:assert/strict'
import {lstat,mkdir,readFile,realpath,writeFile} from 'node:fs/promises'
import {join} from 'node:path'
import {build} from '../../../frontend/node_modules/esbuild/lib/main.js'
import {attachJudgments,load,root,lab,sha} from './records.mjs'
import {check} from './check.mjs'

const args=process.argv.slice(2)
assert(args.every(a=>['--archive-test','--judgment','--html-only'].includes(a)))
const archiveTest=args.includes('--archive-test'), judgment=args.includes('--judgment')
assert(!archiveTest||!judgment)
const archive=archiveTest||judgment
const folder=join(lab,archiveTest?'viewer-test':'viewer')
const entry=judgment?'judgment.html':'index.html'
const filename=name=>judgment&&name!==entry?'judgment-'+name:name
const data=await load(archive)
if (judgment) await attachJudgments(data)
const sources=import.meta.dirname
const [bundle,template,styles]=await Promise.all([
  build({entryPoints:[join(sources,'app.js')],nodePaths:[join(root,'frontend/node_modules')],
    format:'iife',bundle:true,write:false,minify:true,legalComments:'inline'}),
  readFile(join(sources,'index.html'),'utf8'),
  readFile(join(sources,'style.css'),'utf8'),
])
const html=template
  .replace('/* STYLE */',()=>styles)
  .replace('<!-- BUNDLE -->',()=>bundle.outputFiles[0].text.replace(/<\/script/gi,'<\\/script'))
  .replace('<!-- DATA -->',()=>JSON.stringify(data).replaceAll('<','\\u003c'))
assert.equal(await realpath(lab),lab)
await mkdir(folder,{recursive:true})
assert.equal(await realpath(folder),folder)
const save=async (name,body)=>{
  const path=join(folder,filename(name))
  const existing=await lstat(path).catch(err=>{if(err.code!=='ENOENT')throw err})
  assert(!existing||(existing.isFile() && existing.nlink===1))
  await writeFile(path,body)
}
const record=f=>({ifc:f.hash,scene:f.sceneHash,objects:f.items.length})
const runs=data.runs.map(r=>({key:r.key,job_id:r.jobId,verdict:r.submission,
  selected:r.selection,attempts:r.attempts.map(t=>({n:t.n,status:t.status,score:t.score,scene:t.frame&&record(t.frame)}))}))
const manifest={archive,judgment:data.judgment,expected:data.expected,completed:runs.length,index_sha256:sha(html),
  candidates:runs.flatMap(r=>r.attempts).filter(t=>t.scene).length,base:record(data.base),runs}
await save(entry,html)
await save('manifest.json',JSON.stringify(manifest,null,2))
console.log(judgment?'Experiment 13 replay':archive?'Archive UI test':'Experiment 13',manifest.completed,'/',manifest.expected,
  'runs,',manifest.candidates,'candidate scenes,',join(folder,entry))
if (!args.includes('--html-only')) {
  const result=await check(data,join(folder,entry),save)
  result.screenshots=result.screenshots.map(filename)
  await save('check.json',JSON.stringify({...result,index_sha256:sha(html)},null,2))
  console.log('Local browser check',JSON.stringify(result))
}
