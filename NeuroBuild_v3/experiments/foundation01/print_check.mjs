import {startBrowser,until} from '../../scripts/sandbox/loopback_browser.mjs'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {mkdir,writeFile} from 'node:fs/promises'
import assert from 'node:assert/strict'

const target=resolve('runtime/foundations/01/output/pdf')
const tmp=resolve('runtime/foundations/01/tmp/pdfs',String(Date.now()))
await mkdir(tmp,{recursive:true})
await mkdir(target,{recursive:true})
const browser=await startBrowser(tmp,'http://127.0.0.1:1')
const {send,evaluate}=browser
try{
  const file=pathToFileURL(resolve('docs/foundations/01_wall_window.html')).href
  await send('Page.navigate',{url:file})
  await until(()=>evaluate("document.querySelectorAll('svg rect').length===4"),'sheet')
  for (const width of [390,1050]){
    await send('Emulation.setDeviceMetricsOverride',{width,height:1450,deviceScaleFactor:1,mobile:false})
    for (const [i,center] of [3,5,5,4,5,4,4.5,5].entries()){
      const row=await evaluate('(()=>{document.querySelectorAll("button")['+i+'].click();return [document.getElementById("a").innerText,document.getElementById("b").innerText,document.documentElement.scrollWidth<=window.innerWidth]})()')
      assert(row[0].includes("중심 "+[3,3,3,3,5,3,4,4][i]+" m") && row[1].includes("중심 "+center+" m") && row[2])
    }
  }
  await evaluate('view(1); document.fonts.ready.then(()=>true)')
  await send('Emulation.setEmulatedMedia',{media:'print'})
  const {data}=await send("Page.printToPDF",{preferCSSPageSize:true,printBackground:true,displayHeaderFooter:false})
  const pdf=Buffer.from(data,"base64")
  assert.equal((pdf.toString("latin1").match(/\/Type\s*\/Page\b/g)||[]).length,1)
  assert.deepEqual(browser.exceptions,[])
  assert.deepEqual(browser.blocked,[])
  await writeFile(resolve(target,"01_wall_window.pdf"),pdf)
  console.log('PDF bytes',pdf.length,'one page. 16 states, no script errors or external requests.')
}finally{browser.close()}
