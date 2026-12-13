import assert from 'node:assert/strict'
import {pathToFileURL} from 'node:url'
import {startBrowser,until} from '../../scripts/sandbox/loopback_browser.mjs'

export async function check(data,entry,tmp,save) {
  const browser=await startBrowser(tmp,'http://127.0.0.1:1')
  const {send,evaluate}=browser
  const resize=(width,height)=>send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false})
  const pause=()=>evaluate('new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))')
  const snapshot=async name=>{
    await pause()
    assert(await evaluate('document.documentElement.scrollWidth<=window.innerWidth+1'),'layout overflow')
    const {data:png}=await send('Page.captureScreenshot',{format:'png'})
    await save(name,Buffer.from(png,'base64'))
  }
  const verify=()=>{
    assert.deepEqual(browser.exceptions,[])
    assert.deepEqual(browser.blocked,[])
  }
  let attempts=0,questions=0
  try{
    await resize(1500,1000)
    await send('Page.navigate',{url:pathToFileURL(entry).href})
    await until(async()=>{verify();return await evaluate("document.body?.dataset.ready==='yes'")},'review ready',60000)
    for(const [tab,groups] of Object.entries(data.review.groups)){
      if(!groups.length)continue
      await evaluate('document.querySelector("[data-tab='+tab+']").click();true')
      assert.equal(await evaluate("document.querySelectorAll('#list button').length"),groups.length)
      const inspectAll=process.argv[2]==='check'
      for(let i=0;i<groups.length;i++){
        if(!inspectAll && ![0,groups.length-1].includes(i))continue
        const g=groups[i]
        const checkRow=await evaluate('(()=>{document.querySelectorAll("#list button")['+i+'].click();return [document.getElementById("request").textContent,Array.from(document.querySelectorAll(".tile:not([hidden])"),v=>v.dataset.id)]})()')
        assert.equal(checkRow[0],g.request)
        const expect=tab==='main'?[g.original,...g.arms.map(a=>
          (a.attempts.find(t=>t.attempt===a.selection.selected)??a.attempts.filter(t=>t.frame).at(-1))?.frame||'')]:
          tab==='repair'?[g.original,g.initial,...g.arms.map(a=>a.frame||'')]:[g.original,g.positive,g.negative]
        assert.deepEqual(checkRow[1],expect)
        if(tab==='main'){
          for(const [j,arm] of g.arms.entries()){
            for(const t of arm.attempts){
              const id=await evaluate('(()=>{const e=document.querySelectorAll("#stage select")['+j+'];e.value="'+t.attempt+'";e.dispatchEvent(new Event("change"));return e.closest(".tile").dataset.id})()')
              assert.equal(id,t.frame||'')
              attempts++
            }
          }
        }
        if(i===0)await snapshot(tab+'.png')
        questions++
        verify()
      }
    }
    await evaluate("document.querySelector('[data-tab=main]').click();document.querySelector('[data-angle=top]').click();true")
    await resize(390,844)
    await snapshot('mobile.png')
    await evaluate("document.querySelector('[data-tab=reference]').click();true")
    await snapshot('reference.png')
    assert(await evaluate("document.getElementById('reference').innerText.includes('recount')"))
    verify()
    return {questions,attempts,exceptions:browser.exceptions.length,external:browser.blocked.length}
  }finally{browser.close()}
}
