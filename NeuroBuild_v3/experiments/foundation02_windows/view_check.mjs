// Smoke-test the offline HTML in a fresh browser profile with network requests intercepted.
import {mkdir,readFile,writeFile} from 'node:fs/promises'
import {resolve,dirname,join} from 'node:path'
import {fileURLToPath,pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'
import {startBrowser,until} from '../../scripts/sandbox/loopback_browser.mjs'

const here=dirname(fileURLToPath(import.meta.url))
const manifest=resolve(process.argv[2] || join(here,'../../runtime/foundations/02/view.json'))
const html=join(dirname(manifest),'review/index.html')
const out=join(dirname(manifest),'viewer-check-'+Date.now())
await mkdir(out,{recursive:true})
console.log(out)
const {cases}=JSON.parse((await readFile(manifest,'utf8')).replace(/^\uFEFF/,''))
const browser=await startBrowser(out,'http://127.0.0.1:1')
const {send,evaluate}=browser
const screenshot=async name=>{
  const {data}=await send('Page.captureScreenshot',{format:'png'})
  await writeFile(join(out,name+'.png'),Buffer.from(data,'base64'))
}
const query = s=>'document.querySelector('+JSON.stringify(s)+')'
const click = s=>evaluate(query(s)+'.click()')
const text = s=>evaluate(query(s)+'.textContent')
const frame = ()=>evaluate('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(document.body.dataset.draw))))')
const input=async (selector,value)=>{
  await evaluate('(()=>{const el='+query(selector)+'; el.value='+JSON.stringify(value)+'; el.dispatchEvent(new Event("input")); el.dispatchEvent(new Event("change"))})()')
  await frame()
}
try{
  await send('Page.navigate',{url:pathToFileURL(html).href})
  await until(async()=>{
    assert.deepEqual(browser.exceptions,[])
    return evaluate('!!document.body?.dataset.draw')
  },'first frame',90000)
  assert.equal(await evaluate('document.querySelectorAll(".pane").length'),4)
  assert.equal(await evaluate('document.querySelectorAll(".case-btn").length'),cases.length)
  assert.equal(await evaluate('document.querySelector("#notice").hidden'),true)
  assert.equal(await text('h1'),cases[0].title)
  await screenshot('overview')
  // Inspect case navigation and entry status for each arm.
  let checks=0
  for (const [i,c] of cases.entries()) {
    await input('#caseChoice',i)
    assert.equal(await text('h1'),c.title)
    for (const arm of 'ABCD') {
      const run=c.runs.find(r=>r.variant==='base' && r.arm===arm)
      const pane='.pane[data-arm='+arm+']'
      const verdict=run?.pass===true?'통과':run?.pass===false?'미통과':run?'미판정':'기록 없음'
      assert.equal(await text(pane+' .tag'),verdict)
      if (run?.mesh?.f.length) assert.equal(await text(pane+' .hint'),'')
      checks++
    }
  }
  const editable=cases.findIndex(c=>c.runs.some(r=>r.variant==='edit'))
  const sample=editable<0?0:editable
  await input('#caseChoice',sample)
  if (editable>=0) {
    await click('#version button[data-value=edit]'); await frame()
    await click('#version button[data-value=both]'); await frame()
    assert.equal(await evaluate(query('.legend .prev')+'.hidden'),false)
  }
  for (const pose of ['front','top','side','iso']){
    await click('#pose button[data-value='+pose+']')
    await frame()
  }
  await click('#plus')
  await frame()
  assert.ok((await text('#zoom')).includes('120%'))
  await click('#minus')
  await click('#reset')
  await click('#wire')
  await click('#error')
  await click('#clip')
  for (const axis of [0,1,2]){
    await click('#axis button[data-value="'+axis+'"]')
    await input('#position',300+axis*100)
    assert.match(await text('#offset'),/mm$/)
  }
  await click('#flip')
  await click('#pick button[data-value=D]')
  await frame()
  await screenshot('section')
  await click('#solo')
  await frame()
  assert.equal(await evaluate('[...document.querySelectorAll(".orbit")].filter(e=>e.clientWidth>0).length'),1)
  await click('#solo')
  await click('#wire')
  await click('#error')
  await click('#clip')
  await click('#version button[data-value=base]')
  const stepped=cases.findIndex(c=>c.runs.some(r=>r.variant==='base' && r.steps?.length))
  if (stepped>=0) {
    const picked=cases[stepped].runs.find(r=>r.variant==='base' && r.steps?.length)
    await input('#caseChoice',stepped)
    await click('#pick button[data-value='+picked.arm+']')
    await click('nav button[data-value=steps]')
    await click('.step')
    await frame()
    assert.ok((await text('.chosen .pane-foot')).includes(picked.steps[0].label))
  }
  await click('nav button[data-value=input]')
  await click('nav button[data-value=code]')
  if (await evaluate('!!document.querySelector("#detail pre")')) {
    await click('#detail button')
    assert.equal(await text('#modalBody pre'),await text('#detail pre'))
    await click('dialog button')
  }
  await click('nav button[data-value=metrics]')
  for (const width of [1081,865,390]) {
    await send('Emulation.setDeviceMetricsOverride',{width,height:915,deviceScaleFactor:1,mobile:false})
    await frame()
    assert.equal(await evaluate('document.documentElement.scrollWidth<=innerWidth'),true,'horizontal overflow '+width)
  }
  await screenshot('mobile')
  assert.deepEqual(browser.exceptions,[])
  assert.deepEqual(browser.blocked,[])
  const result={cases:cases.length,initialOutcomes:checks,withEdit:editable>=0,withSteps:stepped>=0,
    widths:[1366,1081,865,390],exceptions:browser.exceptions,externalRequests:browser.blocked}
  await writeFile(join(out,'result.json'),JSON.stringify(result,null,2))
  console.log(result)
} finally { browser.close() }
