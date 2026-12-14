// No model text is interpolated into browser commands. CDP gets only sample indices.
import assert from 'node:assert/strict'
import {isDeepStrictEqual} from 'node:util'
import {mkdir,readFile,writeFile} from 'node:fs/promises'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {dirname,join,resolve} from 'node:path'
import {startBrowser,until} from '../../scripts/sandbox/loopback_browser.mjs'

const source=resolve(process.argv[2]||fileURLToPath(new URL('../../runtime/foundations/07/view.json',import.meta.url)))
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
const summary={demo:!!data.demo,embedded:true,widths,rows:data.rows.length,designs:0,states:0,
  available:0,absent:0,shared:0,meshes:Object.keys(data.meshes).length,screens:[]}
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
function examine(index,mode){
  const $=id=>document.getElementById(id)
  const get=sel=>document.querySelector(sel)
  const eq=(a,b,where)=>{if(a!==b)throw Error(index+' '+mode+' '+where)}
  const set=(id,value)=>{
    const el=$(id)
    el.value=String(value)
    eq(el.value,String(value),'option '+id)
    el.dispatchEvent(new Event('change'))
  }
  window.testData??=JSON.parse($('records').textContent)
  const row=window.testData.rows[index]
  const count={designs:0,states:0,available:0,absent:0}
  set('scope',row.scope)
  set('pair',row.pair)
  set('seed',index)
  get('#basis [data-key='+mode+']').click()
  eq(get('#basis [aria-pressed=true]').dataset.key,mode,'active mode')
  get('#tabs [data-key=feedback]').click()
  const methods=row.scope==='synthetic'?'ACD':'ABCD'
  set('left','A')
  set('right','D')
  for(let i=0;i<2;i++){
    $('intents').children[i].click()
    eq($('request').textContent,row.cases[i].request,'request')
    eq($('relation').textContent,mode==='RG'?'모델 R\n'+(row.cases[i].r||'공개 답변 없음'):
      '기준 R\n'+(row.cases[i].reference||'기준식 미표시'),'relation')
    eq(get('#feedback .initial').textContent,row.initial,'initial answer')
    for(const k of methods){
      const arm=row.arms[k],r=arm[mode][i]
      if(k!=='A')set('right',k)
      const n=k==='A'?0:1
      const text=sel=>document.querySelectorAll('#feedback .analysis')[n].querySelector(sel)?.textContent||''
      eq(text('.probe'),k==='D'?row.feedback||'':'','probe')
      eq(text('.diagnosis'),k==='D'||k==='C'?row.diagnosis||'':'','diagnosis')
      eq(text('.reply'),k==='A'?row.initial:arm.reply||'','public reply')
      eq(document.querySelectorAll('#feedback .adopted')[n].textContent,arm.text||'채택된 명령 없음','adoption')
      eq($('status'+n).firstElementChild.classList.contains('good'),r.success,'judgement')
      const options=new Set([...$('step').options].map(o=>o.value))
      for(const sid of Object.keys(r.steps))eq(options.has(sid),true,'step available')
      count.designs++
      for(const sid of options){
        set('step',sid)
        const s=r.steps[sid]
        const has=!!$('card'+n).querySelector('canvas')
        eq(has,!!s?.mesh,k+' '+sid+' mesh')
        eq(!!$('card'+n).querySelector('.metadata .good'),!!s?.metrics?.length&&s.status==='ok',k+' '+sid+' stage')
        count.states++
        if(has)count.available++
        else count.absent++
      }
    }
  }
  get('#tabs [data-key=measured]').click()
  const statuses=new Set([...$('step').options].map(o=>o.value))
  for(const sid of statuses){
    set('step',sid)
    const l=row.arms.A[mode][1].steps[sid]?.metrics||[]
    const r=row.arms.D[mode][1].steps[sid]?.metrics||[]
    const n=$('measurements')?.tBodies[0].rows.length||0
    if(n<Math.max(l.length,r.length)||n>l.length+r.length)throw Error('metric display mismatch')
  }
  get('#tabs [data-key=history]').click()
  eq($('sequence').tBodies[0].rows.length,statuses.size,'step table')
  get('#tabs [data-key=feedback]').click()
  return count
}
try{
  await send('Page.navigate',{url:pathToFileURL(html).href})
  await until(async()=>{
    if(browser.exceptions.length)throw Error(JSON.stringify(browser.exceptions))
    return evaluate('!!document.body?.dataset.draw')
  },'Initial render',90000)
  await safe()
  assert.equal(await evaluate('!!document.querySelector("#notice[hidden]")'),!data.demo)
  const state=()=>evaluate('({scope:scope.value,index:Number(seed.value),left:left.value,right:right.value,stage:step.value})')
  const first=await state()
  summary.first=first
  assert.equal(await evaluate('[...document.querySelectorAll(".view canvas")].every(c=>c.getContext("2d").getImageData(0,0,c.width,c.height).data.some((n,i)=>i%4===3&&n>125))'),true)
  await capture('overview')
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
  }
  for(const [i,row] of data.rows.entries()){
    if(!row.feedback)summary.shared++
    for(const mode of row.scope==='synthetic'?['G']:['G','RG']){
      const counts=await evaluate('('+examine.toString()+')('+i+',"'+mode+'")')
      for(const [k,v] of Object.entries(counts))summary[k]+=v
    }
    await safe()
  }
  for(const tab of ['feedback','measured','history']){
    await click('#tabs [data-key='+tab+']')
    await checkWidth(320)
    await checkWidth(1366)
  }
  await click('#mode [data-key=stats]')
  for(const key of ['RG','G']){
    await click('#basis [data-key='+key+']')
    const scores=await evaluate('[...document.querySelectorAll("#stats tr[data-arm]")].map(t=>[t.dataset.scope,t.dataset.arm,t.cells[1].textContent,t.cells[2].textContent])')
    for(const [scope,k,pairs,singles] of scores){
      const rows=data.rows.filter(r=>r.scope===scope)
      const arr=rows.map(r=>r.arms[k][scope==='synthetic'?'G':key])
      assert.equal(pairs,arr.filter(pair=>pair.every(x=>x.success)).length+' / '+arr.length)
      assert.equal(singles,arr.flat().filter(x=>x.success).length+' / '+arr.flat().length)
    }
    if(key==='RG')await capture('scores')
    await checkWidth(320)
    await checkWidth(1366)
  }
  await click('#stats button')
  assert.equal(await evaluate('!document.querySelector("#compare").hidden&&stats.hidden'),true)
  await safe()
  Object.assign(summary,{exceptions:browser.exceptions,external:browser.blocked})
  await writeFile(join(out,'result.json'),JSON.stringify(summary,null,2))
  console.log(summary)
}finally{browser.close()}
