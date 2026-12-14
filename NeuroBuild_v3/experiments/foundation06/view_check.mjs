// Exercise the file:// review without network access or executing model-provided strings.
import assert from 'node:assert/strict'
import {isDeepStrictEqual} from 'node:util'
import {mkdir,readFile,writeFile} from 'node:fs/promises'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {dirname,join,resolve} from 'node:path'
import {startBrowser,until} from '../../scripts/sandbox/loopback_browser.mjs'

const source=resolve(process.argv[2]||fileURLToPath(new URL('../../runtime/foundations/06/view.json',import.meta.url)))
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
const keys=['ref','R','G','RG','D']
const stages=['original','first','last']
const total={demo:!!data.demo,embedded:true,widths,designs:0,prior:0,shapes:0,steps:0,metrics:0,unavailable:{}}
const state=(r,id)=>data.results[r.result]?.steps[id]
const rows=Object.entries(data.rows).map(([id,row])=>({...row,id}))
const unique=values=>[...new Set(values)]
const seeds=unique(rows.map(r=>r.seed))
const models=unique(rows.map(r=>r.model))
const pairs=unique(rows.map(r=>r.pair))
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
function inspect(parameters){
  // Values passed in are experiment selectors only. All result comparisons stay in Node.
  const $=id=>document.getElementById(id)
  function set(id,x){
    const e=$(id)
    e.value=String(x)
    if(e.value!==String(x))throw Error('Missing selection '+id)
    e.dispatchEvent(new Event('change'))
  }
  for(const [id,value] of Object.entries(parameters))set(id,value)
  const prior=Object.hasOwn(parameters,'sample')
  const output=[]
  const show=(column,step)=>{
    const c=[...column.querySelectorAll('.card')].find(el=>el.dataset.step===step)
    c.click()
    const id=step==='start'?0:1
    return {shape:!!c.querySelector('canvas'),status:c.querySelector('.bar .tag').textContent,
      count:$('details').children[id].querySelectorAll('tbody tr').length,
      caption:c.querySelector('.caption').textContent}
  }
  for(const arm of prior?[null]:$('arms').querySelectorAll('button')){
    if(arm)arm.click()
    const info=[]
    const options=[...$('step').options].map(o=>o.value)
    for(const [i,step] of options.entries()){
      set('step',step)
      for(const [j,column] of [...$('panels').children].entries()){
        if(i===0){
          const start=show(column,'start')
          info.push({id:column.dataset.id,stage:column.querySelector('.column-title .tag').textContent,
            request:document.querySelector('#responses .prompt').textContent,
            relation:document.querySelector('#responses .relation')?.textContent,
            geometry:document.querySelector('#responses .geometry')?.textContent,states:{start}})
        }
        info[j].states[step]=show(column,step)
      }
    }
    output.push(info)
  }
  return output
}
const readCards=params=>evaluate('('+inspect.toString()+')('+JSON.stringify(params)+')')
function check(row,actual,key,series){
  assert.equal(actual.stage==='전체 통과',row.success===true,key+' overall')
  assert.deepEqual(Object.keys(actual.states),Object.keys(series),key+' steps')
  for(const [id,ui] of Object.entries(actual.states)){
    const item=state(row,id),n=item?.metrics?.length||0
    const status=row.at===null?'시점 없음':!item||item.status==='blocked'?'미실행':
      n?(item.ok?'충족':'미달'):item.mesh||['observer','infrastructure'].includes(item.status)?'미측정':'미생성'
    assert.equal(ui.shape,!!item?.mesh,key+' geometry '+id)
    assert.equal(ui.count,n,key+' metrics '+id)
    assert.equal(ui.status,status,key+' judgment '+id)
    if(row.series)for(const [k,v] of Object.entries(row.series[id].target)){
      const fmt=x=>x==null?'—':x!==0&&Math.abs(x)<.0001?x.toExponential(3):x.toLocaleString('ko-KR',{maximumFractionDigits:5})
      assert.ok(ui.caption.includes('목표 '+fmt(v)),key+' target '+k)
      assert.ok(ui.caption.includes('실측 '+fmt(row.series[id].actual?.[k])),key+' observed '+k)
    }
    if(!n)total.unavailable[status]=(total.unavailable[status]||0)+1
    total.shapes+=Number(ui.shape)
    total.metrics+=n
    total.steps++
  }
}
try{
  await send('Page.navigate',{url:pathToFileURL(html).href})
  await until(async()=>{
    if(browser.exceptions.length)throw Error(JSON.stringify(browser.exceptions))
    return evaluate('!!document.body?.dataset.draw')
  },'Initial render',90000)
  await safe()
  const first=await evaluate('({pair:pair.value,arm:document.querySelector("#arms [aria-pressed=true]").dataset.key,step:step.value,seed:+seed.value,model:model.value,ids:[...panels.children].map(c=>c.dataset.id)})')
  total.first=first
  assert.equal(first.arm,'ref')
  assert.equal(first.ids.length,2)
  const [a,b]=first.ids.map(id=>data.rows[id])
  assert.deepEqual(a.series.start.target,b.series.start.target)
  assert.notDeepEqual(a.series[first.step].target,b.series[first.step].target)
  if(a.case==='lean'){
    assert.equal(b.case,'ratio')
    assert.equal(first.step,'x')
  }
  assert.equal(await evaluate('document.querySelectorAll(".card canvas").length'),
    [a,b].flatMap(r=>['start',first.step].map(id=>state(r,id))).filter(x=>x?.mesh).length)
  assert.ok(await evaluate('[...document.querySelectorAll(".card canvas")].every(c=>c.getContext("2d").getImageData(0,0,c.width,c.height).data.some((n,i)=>i%4===3&&n>125))'))
  await capture('overview')
  await click('#help')
  await click('dialog button')
  await click('#plus')
  assert.equal(await evaluate('reset.textContent'),'120%')
  await click('#minus')
  if(!await evaluate('overlay.disabled')){
    await click('#overlay')
    assert.ok(await evaluate('!before.hidden'))
    await click('#overlay')
  }
  for(const k of ['front','side','top','iso'])await click('#pose [data-key='+k+']')
  await click('#reset')
  for(const w of widths){
    await checkWidth(w)
    if(w===390)await capture('mobile-overview')
  }
  await checkWidth(1366)
  for(const pair of pairs)for(const model of models)for(const seed of seeds){
    const actual=await readCards({pair,model,seed})
    for(const [i,arm] of keys.entries()){
      const expected=rows.filter(r=>r.pair===pair&&r.model===model&&r.seed===seed&&r.arm===arm)
      assert.equal(expected.length,2)
      assert.deepEqual(actual[i].map(v=>v.id).sort(),expected.map(e=>e.id).sort())
      for(const ui of actual[i]){
        const r=data.rows[ui.id]
        assert.ok(r.request===ui.request,'Korean request '+ui.id)
        if(arm!=='D')assert.ok((r.relation||'공개 답변 없음')===ui.relation,'R text '+ui.id)
        assert.ok((r.geometry||'공개 답변 없음')===ui.geometry,'G / direct text '+ui.id)
        check(r,ui,ui.id,r.series)
        total.designs++
      }
    }
    await safe()
  }
  assert.equal(total.designs,rows.length)
  await click('#mode [data-key=stats]')
  for(const [i,scope] of ['all','old','new'].entries()){
    await click('#stats .segments button:nth-child('+(i+1)+')')
    const actual=await evaluate('[...document.querySelectorAll("#score tbody tr")].map(el=>[el.dataset.model,el.dataset.arm,el.cells[2].textContent,el.cells[5].textContent])')
    for(const [model,arm,score,hits] of actual){
      const section=rows.filter(r=>r.model===model&&r.arm===arm&&(scope==='all'||r.scope===scope))
      const outcomes=Object.values(Object.groupBy(section,r=>r.pair+'/'+r.seed))
      assert.equal(score,outcomes.length?outcomes.filter(p=>p.every(r=>r.success)).length+' / '+outcomes.length:'계산 불가')
      assert.equal(hits,section.length?section.filter(r=>r.success).length+' / '+section.length:'계산 불가')
    }
    if(i===0){
      await capture('scores')
      await checkWidth(390)
      await checkWidth(1366)
    }
  }
  await click('#stats .segments button:first-child')
  await click('#matrix tbody button')
  assert.ok(await evaluate('!study.hidden&&stats.hidden'))
  if(Object.keys(data.prefix).length){
    await click('#mode [data-key=prior]')
    await capture('history')
    await checkWidth(390)
    await capture('mobile-history')
    await checkWidth(320)
    await checkWidth(1366)
    for(const [key,row] of Object.entries(data.prefix)){
      const [actual]=await readCards({sample:row.case,oldSeed:row.seed})
      assert.equal(actual.length,3)
      for(const [i,name] of stages.entries()){
        assert.equal(actual[i].id,key+'/'+name)
        assert.ok(actual[i].request===row.request,'Old request '+key)
        check(row[name],actual[i],key+'/'+name,row.params)
      }
      total.prior++
    }
    await click('#mode [data-key=pair]')
  }
  await safe()
  Object.assign(total,{exceptions:browser.exceptions,external:browser.blocked})
  await writeFile(join(out,'result.json'),JSON.stringify(total,null,2))
  console.log(total)
}finally{browser.close()}
