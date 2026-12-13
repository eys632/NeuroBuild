import assert from 'node:assert/strict'
import {join} from 'node:path'
import {mkdir,readFile,realpath,writeFile} from 'node:fs/promises'
import {build} from '../../../frontend/node_modules/esbuild/lib/main.js'
import {load,root,lab,sha} from './records.mjs'
import {check} from './check.mjs'

const [mode,tmp]=process.argv.slice(2)
assert(['build','check','archive-test','preview'].includes(mode))
const test=mode==='archive-test'
const here=import.meta.dirname
const out=join(lab,'viewer')
assert.equal(await realpath(out),out)
assert.equal(await realpath(tmp),tmp)
const preview=test||mode==='preview'
const data=await load(test,preview)
const entry=join(preview?tmp:out,'index.html')
const [bundle,template,css]=await Promise.all([
  build({entryPoints:[join(here,'app.js')],nodePaths:[join(root,'frontend/node_modules')],
    bundle:true,format:'iife',minify:true,write:false,legalComments:'inline'}),
  readFile(join(here,'index.html'),'utf8'),readFile(join(here,'style.css'),'utf8')])
const html=template.replace('/* styles */',()=>css)
  .replace('<!-- records -->',()=>JSON.stringify(data).replaceAll('<','\\u003c'))
  .replace('<!-- bundle -->',()=>bundle.outputFiles[0].text.replace(/<\/script/gi,'<\\/script'))
const save=async(name,bytes)=>{
  const path=join(out,name)
  try{await writeFile(path,bytes,{flag:'wx'})}
  catch(err) {
    if(err.code!=='EEXIST')throw err
    assert.equal(sha(await readFile(path)),sha(bytes),'Different existing file '+name)
  }
}
if(preview)await writeFile(entry,html,{flag:'wx'})
else if(mode==='build')await save('index.html',html)
assert.equal(sha(await readFile(entry)),sha(html),'Source changed since viewer build')
const json=obj=>JSON.stringify(obj,null,2)+'\n'
const index_sha256=sha(html)
const digest={test,index_sha256,pairs:data.pairs.length,runs:data.runs.length,attempts:data.attempts,
  reviews:data.joined, dialogue:data.dialogue.length,repair:data.repair.length,
  replay:data.replay.length,deliveries:data.deliveries.length,report_sha256:sha(data.report),scenes:Object.keys(data.scenes).length,bytes:Buffer.byteLength(html)}
if(!preview){
  const manifest=json({...digest,inputs:data.hashes})
  if(mode==='build')await save('manifest.json',manifest)
  else assert.equal(sha(await readFile(join(out,'manifest.json'))),sha(manifest))
}
if(mode!=='build') {
  const result=await check(data,entry,tmp,async (name,bytes)=>{
    if(!test&&mode==='check'){
      const dir=join(out,'screens')
      await mkdir(dir,{recursive:true})
      assert.equal(await realpath(dir),dir)
      try {await writeFile(join(dir,name),bytes,{flag:'wx'})}
      catch(e) {if(e.code!=='EEXIST')throw e}
    }
  })
  Object.assign(digest,result)
  if(!preview)await save('check.json',json(digest))
}
console.log(JSON.stringify(digest))
