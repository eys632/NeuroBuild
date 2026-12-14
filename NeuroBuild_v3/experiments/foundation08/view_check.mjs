// No model text is interpolated into browser commands. CDP gets only sample indices.
import assert from 'node:assert/strict'
import {isDeepStrictEqual} from 'node:util'
import {mkdir,readFile,writeFile} from 'node:fs/promises'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {dirname,join,resolve} from 'node:path'
import {startBrowser,until} from '../../scripts/sandbox/loopback_browser.mjs'

const source=resolve(process.argv[2]||fileURLToPath(new URL('../../runtime/foundations/08/view.json',import.meta.url)))
const html=join(dirname(source),'review/index.html')
const out=join(dirname(source),'viewer-check-'+Date.now())
const read=async p=>readFile(p,'utf8')
const data=JSON.parse((await read(source)).replace(/^\uFEFF/,''))
const embedded=(await read(html)).match(/<script id="records" type="application\/json">([\s\S]+?)<\/script>/)
assert.ok(embedded&&isDeepStrictEqual(JSON.parse(embedded[1]),data),'Embedded evidence mismatch')
await mkdir(out,{recursive:true})
console.log(out)
const browser=await startBrowser(out,'http://127.0.0.1:1')
const {evaluate,send}=browser
const frame=()=>evaluate('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(document.body.dataset.draw))))')
const capture=async name=>writeFile(join(out,name+'.png'),Buffer.from((await send('Page.captureScreenshot',{format:'png'})).data,'base64'))
const click=async sel=>{await evaluate('document.querySelector('+JSON.stringify(sel)+').click()');await frame()}
const widths=[1366,1120,880,760,690,390,320]
const summary={retro:data.retro,embedded:true,widths,rows:data.rows.length,designs:0,states:0,
  available:0,absent:0,invalid:0,meshes:Object.keys(data.meshes).length,screens:[]}
const checkWidth=async width=>{
  await send('Emulation.setDeviceMetricsOverride',{width,height:width<450?885:1000,deviceScaleFactor:1,mobile:false})
  await frame()
  assert.equal(await evaluate('document.documentElement.scrollWidth<=innerWidth'),true,'Horizontal overflow '+width)
}
const safe=async()=>{
  assert.deepEqual(browser.exceptions,[])
  assert.deepEqual(browser.blocked,[])
  assert.equal(await evaluate('document.scripts.length===2&&!document.querySelector("main img,main svg,iframe")'),true)
}

// Run every sample through the actual controls. Match text byte-for-byte after JSON decoding.
function examine(index){
  const $=id=>document.getElementById(id)
  const eq=(a,b,where)=>{if(a!==b)throw Error(index+' '+where+' '+String(a).slice(0,80)+' vs '+String(b).slice(0,80))}
  const set=(id,value)=>{
    const el=$(id)
    el.value=String(value)
    eq(el.value,String(value),'option '+id)
    el.dispatchEvent(new Event('change'))
  }
  const tab=name=>document.querySelector('#tabs [data-key='+name+']').click()
  window.testData??=JSON.parse($('records').textContent)
  const data=window.testData,row=data.rows[index]
  const count={designs:0,states:0,available:0,absent:0,invalid:0}
  set('scope',row.scope)
  set('pair',row.pair)
  set('seed',index)
  set('left','R0G0')
  for(let side=0;side<2;side++){
    $('intents').children[side].click()
    eq($('request').textContent,row.cases[side].request.split('\n')[0],'request')
    for(const k of data.methods){
      set('right',k)
      tab('flow')
      const flow=$('flow').querySelectorAll('.analysis')[1]
      const v=row.arms[k][side]
      const doc=data.docs[v.token]
      const rel=data.relations[v.rid],geo=data.geometry[v.gid]
      const expectedR=v.rid.includes('*')?JSON.stringify(rel.trees,null,2):data.calls[v.rid].text||'응답 없음'
      const expectedG=v.gid.includes('*')?JSON.stringify(geo.rows,null,2):data.calls[v.gid].text||'응답 없음'
      eq(flow.querySelector('.rtext').textContent,expectedR,'R')
      eq(flow.querySelector('.gtext').textContent,expectedG,'G')
      eq(flow.querySelector('.f2')?.textContent,doc?.f2,'compiled document')
      eq($('status1').firstElementChild.classList.contains('good'),v.success,'full verdict')
      const ids=[...$('step').options].map(e=>e.value)
      eq(ids.join(),Object.keys(rel.states).join(),'stages')
      tab('history')
      eq($('sequence').tBodies[0].rows.length,ids.length,'step table')
      count.designs++
      for(const sid of ids){
        set('step',sid)
        const s=doc?.steps[sid]
        const card=$('card1')
        const has=!!card.querySelector('canvas')
        eq(has,!!s?.mesh,k+' '+sid+' available')
        eq(card.querySelector('.view').dataset.mesh,s?.mesh,k+' '+sid+' mesh')
        eq(!!card.querySelector('.metadata .good'),!!(s?.verdict?s.correct:s?.status==='ok'),'step verdict')
        count.states++
        if(sid.startsWith('bad'))count.invalid++
        if(has)count.available++
        else count.absent++
      }
    }
  }
  tab('measured')
  const get=k=>data.docs[row.arms[k][1].token]?.steps
  for(const s of [...$('step').options].map(o=>o.value)){
    set('step',s)
    const l=get($('left').value)?.[s]?.metrics||[]
    const r=get($('right').value)?.[s]?.metrics||[]
    const n=$('measurements')?.tBodies[0].rows.length||0
    if(n<Math.max(l.length,r.length)||n>l.length+r.length)throw Error('metric display mismatch '+index+' '+s)
  }
  tab('flow')
  return count
}
try{
  await send('Page.navigate',{url:pathToFileURL(html).href})
  await until(async()=>{
    if(browser.exceptions.length)throw Error(JSON.stringify(browser.exceptions))
    return evaluate('!!document.body?.dataset.draw')
  },'Initial render',90000)
  await safe()
  assert.equal(await evaluate('!!document.querySelector("#notice[hidden]")'),true)
  const state=()=>evaluate('({scope:scope.value,index:Number(seed.value),left:left.value,right:right.value,stage:step.value})')
  const first=await state()
  summary.first=first
  assert.equal(await evaluate('[...document.querySelectorAll(".view canvas")].every(c=>c.getContext("2d").getImageData(0,0,c.width,c.height).data.some((n,i)=>i%4===3&&n>125))'),true)
  assert.ok(await evaluate('document.querySelectorAll(".view canvas").length>0'))
  assert.equal(first.left,'R0G0')
  assert.equal(first.right,data.retro?'R0G2':'R1G2')
  await capture('overview')
  await click('#original')
  assert.equal((await state()).stage,'start')
  await capture('initial')
  await evaluate('step.value="xy";step.dispatchEvent(new Event("change"))')
  await frame()
  await click('#plus')
  assert.equal(await evaluate('reset.textContent'),'120%')
  if(!await evaluate('overlay.disabled')){
    await click('#overlay')
    assert.equal(await evaluate('!legend.hidden'),true)
    await click('#overlay')
  }
  for(const k of ['front','side','top','iso'])await click('#pose [data-key='+k+']')
  await click('#reset')
  for(const width of widths){
    await checkWidth(width)
    if(width===390)await capture('mobile')
  }
  await checkWidth(1366)
  for(const [i,name] of ['recovery','loss','unresolved'].entries()){
    const button='#quick button:nth-child('+(i+1)+')'
    if(await evaluate('document.querySelector('+JSON.stringify(button)+').disabled'))continue
    await click(button)
    summary.screens.push({name,...await state()})
    await capture(name)
    await click("#original")
    await capture(name+"-initial")
  }
  for(let i=0;i<data.rows.length;i++){
    const totals=await evaluate('('+examine.toString()+')('+i+')')
    for(const [k,v] of Object.entries(totals))summary[k]+=v
    await safe()
  }
  assert.equal(summary.designs,data.rows.length*data.methods.length*2)
  for(const tab of ['flow','measured','history']){
    await click('#tabs [data-key='+tab+']')
    await checkWidth(320)
    await checkWidth(1366)
  }
  await click('#mode [data-key=stats]')
  const scores=await evaluate('[...document.querySelectorAll("#stats tr[data-arm]")].map(t=>[t.dataset.scope,t.dataset.arm,t.cells[1].textContent,t.cells[2].textContent])')
  assert.equal(scores.length,new Set(data.rows.map(row=>row.scope)).size*data.methods.length)
  for(const [scope,k,pairs,singles] of scores){
    const arr=data.rows.filter(r=>r.scope===scope).map(r=>r.arms[k])
    assert.equal(pairs,arr.filter(pair=>pair.every(x=>x.success)).length+' / '+arr.length)
    assert.equal(singles,arr.flat().filter(x=>x.success).length+' / '+arr.flat().length)
  }
  await capture('scores')
  await checkWidth(320)
  await checkWidth(1366)
  await click('#stats button')
  assert.equal(await evaluate('!document.querySelector("#compare").hidden&&stats.hidden'),true)
  await safe()
  Object.assign(summary,{exceptions:browser.exceptions,external:browser.blocked})
  await writeFile(join(out,'result.json'),JSON.stringify(summary,null,2))
  console.log(summary)
}finally{browser.close()}
