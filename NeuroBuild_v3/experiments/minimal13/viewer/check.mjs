import assert from 'node:assert/strict'
import {mkdtemp,mkdir,realpath} from 'node:fs/promises'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {startBrowser,until} from '../../../scripts/sandbox/loopback_browser.mjs'
import {lab} from './records.mjs'

export async function check(data,entry,save) {
  const tmp=join(lab,'viewer-test')
  await mkdir(tmp,{recursive:true})
  assert.equal(await realpath(tmp),tmp)
  // Browse the actual offline file. The helper uses an isolated Chrome profile and
  // rejects external requests. Its allowed origin points to an unused restricted port.
  const browser=await startBrowser(await mkdtemp(join(tmp,'browser-')),'http://127.0.0.1:1')
  const {send,evaluate}=browser
  const screenshots=[]
  const frame=()=>evaluate('new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))')
  async function capture(name) {
    await frame()
    const {data:png}=await send('Page.captureScreenshot',{format:'png'})
    await save(name,Buffer.from(png,'base64'))
    screenshots.push(name)
  }
  const layout=(width,height)=>send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false})
  const select=(id,value)=>evaluate(`(()=>{const x=document.getElementById(${JSON.stringify(id)});x.value=${JSON.stringify(value)}; x.dispatchEvent(new Event("change"));return x.value})()`)
  const verify=()=>{assert.deepEqual(browser.exceptions,[]);assert.deepEqual(browser.blocked,[])}
  let attempts=0,scenes=0,switched=false,selection=false,judgments=0
  try {
    await layout(1480,980)
    await send('Page.navigate',{url:pathToFileURL(entry).href})
    await until(()=>{verify();return evaluate('document.querySelectorAll("#runs button").length>0')},'local comparison')
    assert.equal(await evaluate('document.querySelectorAll("#runs button").length'),data.runs.length)
    for (const [i,r] of data.runs.entries()) {
      const key=await evaluate(`(()=>{const b=document.querySelectorAll('#runs button')[${i}];b.click();return b.dataset.key})()`)
      assert.equal(key,r.key)
      assert.equal(await evaluate("document.getElementById('request').textContent"),r.request)
      assert.equal(await evaluate("document.querySelectorAll('canvas').length"),2)
      if (r.selection?.chosen) {
        const active=await evaluate('document.querySelector("#timeline button.chosen").dataset.attempt')
        assert.equal(active,String(r.selection.chosen))
        selection=true
      }
      for (const [j,t] of r.attempts.entries()) {
        const focused=await evaluate(`(()=>{
          const b=document.querySelectorAll('#timeline [data-attempt]')[${j}];b.click()
          return [document.getElementById('score').dataset.tone,location.hash,
            document.querySelector('#after .note').textContent,
            document.getElementById('details').textContent]
        })()`)
        assert.equal(focused[0],t.score)
        assert.equal(focused[1],'#'+key+'.'+t.n)
        if (t.frame) {
          assert(focused[3].includes(t.frame.hash))
          if (t.frame.items.length) assert.equal(focused[2],'')
          if (data.judgment) {
            const count=await evaluate("document.querySelectorAll('#replay .reviewed').length")
            assert.equal(count,Object.keys(t.judgments??{}).length)
            judgments+=count
          }
          scenes++
          if (scenes===1) await capture('preview.png')
          if (!switched && r.attempts.some(x=>x.frame && x.n!==t.n)) {
            const other=r.attempts.find(x=>x.frame&&x.n!==t.n)
            assert.equal(await select('reference',String(other.n)),String(other.n))
            await capture('compare.png')
            await select('reference','')
            switched=true
          }
          if (r.selectedIds.length && !screenshots.includes('object.png')) {
            assert.equal(await select('scope',r.selectedIds[0]),r.selectedIds[0])
            await evaluate("document.querySelector('[data-view=x]').click()")
            await capture('object.png')
            await select('scope','')
            await evaluate("document.querySelector('[data-view=iso]').click()")
          }
        } else assert(focused[2].length>0)
        attempts++
      }
      verify()
    }
    for (const id of ['arm','seed','task','filter']) {
      const options=await evaluate(`Array.from(document.getElementById('${id}').options).map(o=>o.value)`)
      for (const value of options.slice(1)) {
        assert.equal(await select(id,value),value)
        const count=await evaluate("document.querySelectorAll('#runs button').length")
        if (id!=='filter') assert.equal(count,data.runs.filter(r=>String(r[id])===value).length)
      }
      await select(id,options[0])
    }
    await evaluate("document.querySelector('#runs button').click(); document.querySelector('[data-view=top]').click();document.getElementById('reset').click()")
    await frame()
    const widthOK=()=>evaluate('document.documentElement.scrollWidth<=document.documentElement.clientWidth')
    assert(await widthOK(),'Desktop overflow')
    await layout(390,844)
    await capture('mobile.png')
    assert(await widthOK(),'Mobile overflow')
    verify()
    if (data.judgment) assert.equal(judgments,data.judgment.completed)
    return {source:data.judgment?'experiment-13-replay':data.archive?'archive-12':'experiment-13',
      jobs:data.runs.length,attempts,scenes,switched,selection,judgments,
      exceptions:browser.exceptions.length,external:browser.blocked.length,screenshots}
  } finally {
    browser.close()
  }
}
