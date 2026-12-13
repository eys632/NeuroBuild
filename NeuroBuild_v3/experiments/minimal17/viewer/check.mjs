import assert from 'node:assert/strict'
import {pathToFileURL} from 'node:url'
import {startBrowser,until} from '../../../scripts/sandbox/loopback_browser.mjs'

export async function check(data,entry,tmp,save){
  const browser=await startBrowser(tmp,'http://127.0.0.1:1')
  const {send,evaluate}=browser
  function verify(){
    assert.deepEqual(browser.exceptions,[])
    assert.deepEqual(browser.blocked,[])
  }
  const resize=(width,height)=>send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false})
  const pause=()=>evaluate('new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))')
  const snapshot=async name=>{
    await pause()
    assert(await evaluate('document.documentElement.scrollWidth<=window.innerWidth+1'),'layout overflow')
    const {data:png}=await send('Page.captureScreenshot',{format:'png'})
    await save(name,Buffer.from(png,'base64'))
  }
  const click=(selector)=>evaluate('document.querySelector('+JSON.stringify(selector)+').click();true')
  const set=(selector,val)=>evaluate('(()=>{const e=document.getElementById('+JSON.stringify(selector)+');e.value='+
    JSON.stringify(String(val))+';e.dispatchEvent(new Event("change"));return e.value})()')
  const read=ids=>evaluate(JSON.stringify(ids)+'.map(id=>document.getElementById(id)?.textContent??null)')
  const same=(text,value)=>assert.deepEqual(text===null?null:JSON.parse(text),JSON.parse(JSON.stringify(value??null)))
  const shape=async (left,right)=>{
    const paths=await evaluate('["before","after"].map(id=>document.getElementById(id).dataset.scene)')
    assert.deepEqual(paths,[left||'',right||''])
    const [text]=await read(['mesh-evidence'])
    const frames=JSON.parse(text)
    for(const [index,key] of [left,right].entries()){
      if(!key){assert.equal(frames[index],null);continue}
      const f=data.scenes[key]
      assert.equal(frames[index].ifc,f.hash)
      assert.equal(frames[index].scene,f.sceneHash)
      assert.deepEqual(frames[index].objects.map(o=>o.mesh),f.items.map(o=>o.hash))
    }
  }
  let queries=0,attempts=0,reviews=0,rendered=0
  try {
    await resize(1480,990)
    await send('Page.navigate',{url:pathToFileURL(entry).href})
    await until(()=>{verify();return evaluate('!!document.querySelector("#report-text")')},'offline viewer')
    same((await read(['report-text']))[0],data.report)
    same((await read(['hashes']))[0],data.hashes)
    await snapshot('report.png')
    await click('#pairs')
    await snapshot('pairs.png')
    for(const [tab,collection] of [['pairs',data.pairs],['runs',data.runs]]) {
      await click('#'+tab)
      assert.equal(await evaluate('document.querySelectorAll("#list button").length'),collection.length)
      for(const [i,r] of collection.entries()){
        await click('#list button:nth-child('+(i+1)+')')
        const [key,request,subject]=await read(['code','request','subject'])
        assert.equal(key,r.key)
        assert.equal(request,r.request)
        assert.equal(subject,'선택 객체  '+(r.selected_ids.join('  ·  ')||'없음'))
        assert.equal(await evaluate('document.querySelectorAll("canvas").length'),2)
        if(tab==='pairs'){
          await shape(r.positive.scene,r.negative.scene)
          for(const side of ['positive','negative']) {
            const [truth,result]=await read([side+'-truth',side+'-result'])
            same(truth,r[side].truth)
            same(result,r[side].result)
            for(const method of ['V','W']){
              const v=r[side].result?.[method]
              if(v){
                const [status]=await read([side+'-'+method])
                assert(status.endsWith(v.passed==null?'미평가':v.passed?'통과':'차단'))
              }
            }
          }
          if(!i){
            const painted=await evaluate('Array.from(document.querySelectorAll("canvas"),c=>{const a=document.createElement("canvas");a.width=a.height=64;const b=a.getContext("2d");b.drawImage(c,0,0,64,64);return new Set(new Uint32Array(b.getImageData(0,0,64,64).data.buffer)).size})')
            assert(painted.every(n=>n>4),'empty WebGL canvas')
            await set('mode','op')
            await shape(r.original,r.positive.scene)
            await set('mode','on')
            await shape(r.original,r.negative.scene)
          }
        } else {
          const [state,chosen]=await read(['run-state','run-stage'])
          same(state,r.state)
          same(chosen,r.stages.find(a=>a.n===r.state.chosen)??r.stages[0])
          if(!r.stages.length)await shape(r.original,null)
          for(const a of r.stages){
            assert.equal(await set('mode',a.n),String(a.n))
            const [shown]=await read(['run-stage'])
            same(shown,a)
            await shape(r.original,a.scene)
            attempts++
            reviews+=a.reviews.length
            if(a.scene && !rendered++)await snapshot('runs.png')
          }
        }
        queries++
        verify()
      }
    }
    let extras=0
    for(const group of ['replay','repair','dialogue','deliveries']){
      await click('#'+group)
      assert.equal(await evaluate('document.querySelectorAll("#list button").length'),data[group].length)
      for(const [i,row] of data[group].entries()){
        await click('#list button:nth-child('+(i+1)+')')
        same((await read(['audit-row']))[0],row)
        if(group==='repair')await shape(row.from,row.to)
        if(i===0)await snapshot(group+'.png')
        extras++
        verify()
      }
    }
    assert.equal(attempts,data.attempts)
    assert.equal(reviews,data.joined)
    await click('#pairs')
    await click('[data-angle=top]')
    await resize(390,844)
    await snapshot('mobile.png')
    await click('#report')
    await snapshot('mobile-report.png')
    verify()
    return {dom:{queries,extras,attempts,reviews,rendered,paired_scenes:2*data.pairs.length,
      exceptions:browser.exceptions.length,external:browser.blocked.length}}
  } finally {browser.close()}
}
