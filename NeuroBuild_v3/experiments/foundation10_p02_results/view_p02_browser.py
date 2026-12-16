"""Offline Chrome verification of review10.html with the existing study 9 browser adapter.

Only the review file and the test code are mounted read-only in the isolated
browser. CDP uses anonymous pipes. No project profile or HTTP server is used.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

ADAPTER = "b83465ea1a18ce15f454231b01225a5940d62e633cf12863784ea695e2a5d494"


def check(value, why):
    if not value:
        raise RuntimeError(why)


def adapter(path):
    check(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1
          and hashlib.sha256(path.read_bytes()).hexdigest() == ADAPTER, "unverified browser")
    return path


def launch(candidate=None):
    script = Path(__file__).absolute()
    base = adapter(script.parent.parent / "foundation09/browser09.py")
    operations = script.parents[2] / "runtime/foundations/10/s10-20261216-p02/operations"
    html = operations / "review10.html"
    if candidate is not None:
        html = Path(candidate).absolute()
        check(html.is_relative_to(operations / "viewer-test") and html.name == "review10.html",
              "candidate outside viewer-test")
    check(script.resolve(strict=True) == script and html.resolve(strict=True) == html
          and html.is_file() and html.stat().st_nlink == 1 and not html.stat().st_mode & 0o077,
          "expected a private p02 review")
    browser = Path(shutil.which("google-chrome", path="/usr/bin:/usr/local/bin")
                   or "/usr/bin/chromium").resolve(strict=True)
    if browser.name == "google-chrome":
        browser = browser.with_name("chrome")
    check(browser.is_file() and (browser.is_relative_to("/usr") or browser.is_relative_to("/opt")),
          "system Chromium required")
    folder = operations / "viewer-test"
    check(folder.resolve() == folder, "linked test folder")
    folder.mkdir(mode=0o700, exist_ok=True)
    output = folder / uuid.uuid4().hex
    output.mkdir(mode=0o700)
    print(output, flush=True)
    for name in ("tmp", "profile", "home", "cache", "config", "data", "run", "crashes"):
        (output / name).mkdir(mode=0o700)
    command = ["/usr/bin/bwrap", "--unshare-all", "--die-with-parent", "--clearenv",
               "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "HOME", "/evidence/home",
               "--setenv", "LANG", "C.UTF-8", "--setenv", "TMPDIR", "/tmp",
               "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib",
               "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/bin", "/bin"]
    if not browser.is_relative_to("/usr"):
        command += ["--ro-bind", str(browser.parent), str(browser.parent)]
    for path in ("/etc/fonts", "/etc/ld.so.cache", "/etc/nsswitch.conf", "/etc/localtime"):
        command += ["--ro-bind-try", path, path]
    command += ["--dev", "/dev", "--proc", "/proc", "--bind", str(output), "/evidence",
                "--bind", str(output / "tmp"), "/tmp", "--ro-bind", str(html), "/review.html",
                "--ro-bind", str(base), "/test.py", "--ro-bind", str(script), "/check.py",
                "--chdir", "/evidence", "--", "/usr/bin/python3", "-I", "-B",
                "/check.py", "--isolated", str(browser)]
    env = dict(PATH="/usr/bin:/bin", HOME=str(output / "home"), TMPDIR=str(output / "tmp"), LANG="C.UTF-8")
    subprocess.run(command, env=env, check=True, stdin=subprocess.DEVNULL, timeout=150)


FILTERS = """
const data=JSON.parse(q('#review').textContent)
let valid=true
const stats={}
for(const outcome of ['recovered','lost','all']){
  click('#outcomes [data-code="'+outcome+'"]')
  stats[outcome]=all('#catalog button').length
  valid &&= stats[outcome]===data.pairs.filter(p=>outcome==='all'||outcome===p.outcome).length
}
for(const family of [1,2,3,4,5,6]){
  choose('#family',family)
  valid &&= all('#catalog button').length===6
  choose('#seed',101)
  valid &&= all('#catalog button').length===2
  choose('#seed','')
}
click('#clear')
click('#help')
valid &&= q('#info').open && all('#totals tbody tr').length===2
click('#info button')
click('#probes')
valid &&= q('#probe').open && all('#task option').length===12
let diagnostic=0
for(let i=0;i<data.probes.length;i++) {
  choose('#task',i)
  const probe=data.probes[i]
  const coords=all('#coordinates tbody tr')
  valid &&= coords.length===5
  for(const [n,entry] of Object.values(probe.steps).entries()){
    const row=coords[n]
    valid &&= Number(row.cells[2].textContent)===entry.truth.start
    if(Number.isFinite(entry.direct?.start))
      valid &&= Math.abs(Number(row.cells[3].textContent.replaceAll(',',''))-entry.direct.start)<.0001
    if(Number.isFinite(entry.operator?.start))
      valid &&= Math.abs(Number(row.cells[5].textContent.replaceAll(',',''))-entry.operator.start)<.0001
    diagnostic+=2
  }
}
choose('#task',0)
click('#probe button')
return {valid,...stats,diagnostic}
"""

CHECK_STATES = """
const data=JSON.parse(q('#review').textContent)
const mismatches=[]
const counts={shown:0,absent:0,unsupported:0,steps:0,commands:0}
choose('#family',String(FAMILY))
const subset=data.pairs.filter(r=>r.family===FAMILY)
for(const [k,p] of subset.entries()){
  all('#catalog button')[k].click()
  if(!q('#original').textContent.includes(data.families[FAMILY].requests[p.intent])) mismatches.push('request')
  const ids=Object.keys(data.families[FAMILY].edits)
  if(all('#history tbody tr').length!==15 || all('#steps button').length!==15) mismatches.push('length')
  for(const [j,id] of ids.entries()){
    all('#steps button')[j].click()
    for(const [side,key] of p.keys.entries()){
      const item=data.cases[key]
      const step=item.states[id], pane=all('#drawings .pane')[side]
      const logic=all('#logic article')[side]
      const display=all('#measures article')[side]
      counts.steps++
      if(step.saved&&!step.unsupported){
        counts.shown++
        if(!pane.querySelector('canvas') || pane.querySelector('.blank')) mismatches.push('mesh')
      }else{
        if(step.unsupported) counts.unsupported++
        else counts.absent++
        if(pane.querySelector('canvas') || !pane.querySelector('.blank span')?.textContent) mismatches.push('missing')
      }
      if(step.saved){
        for(const obj of Object.values(step.objects)) if(!display.textContent.includes(obj.sha256)) mismatches.push('source')
        if(step.feature && pane.querySelectorAll('.numbers b').length!==3) mismatches.push('position')
      }
      if(item.text!=null && !logic.textContent.includes(item.text)) mismatches.push('source text')
      if(item.arm==='operator' && item.row.selected==null && item.text?.includes('place')
         && !logic.textContent.includes('원문에 place 표기')) mismatches.push('unknown selection')
      if(logic.querySelectorAll('.formula').length!==item.placements.length) mismatches.push('place')
      counts.commands+=item.placements.length
    }
  }
}
return {...counts,errors:mismatches.length,sample:mismatches.slice(0,5)}
"""

CAMERA = """
click('#clear')
const data=JSON.parse(q('#review').textContent)
const k=data.pairs.findIndex(p=>p.keys.every(key=>{
  const s=data.cases[key].states
  return ['start','x','xy'].every(id=>s[id].saved&&!s[id].unsupported)
}))
if(k<0) return null
all('#catalog button')[k].click()
click('#steps button:nth-child(2)')
click('#zoom');await wait()
const original=digest()
click('[data-angle=side]');await wait()
const side=digest()
click('#zoomIn');await wait()
const zoomed=digest()
click('#zoom');await wait()
const reset=digest()
click('#wire');await wait()
const overlay=digest()
click('#wire')
click('[data-mode=start]')
choose('#arm','operator')
click('#steps button');await wait()
const base=digest()
click('#steps button:nth-child(2)');await wait()
const changed=digest()
click('[data-mode=previous]')
click('#steps button:nth-child(3)')
const prev=q('.pane h3').textContent.includes('변수 1')
click('[data-mode=intents]');await wait()
const intents=q('#original').textContent.includes(data.families[data.pairs[k].family].requests.a)
  && q('#original').textContent.includes(data.families[data.pairs[k].family].requests.b)
click('[data-mode=arms]')
click('#steps button:nth-child(2)')
click('#wire')
await wait()
return {original,side,zoomed,reset,overlay,base,changed,prev,intents}
"""


def verify(ui):
    result = dict(browser=ui.call("Browser.getVersion")["product"], gpu=False, network=False, layout={},
                  html_sha256=hashlib.sha256(Path("/review.html").read_bytes()).hexdigest())
    target = ui.call("Target.createTarget", url="about:blank")["targetId"]
    ui.session = ui.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
    ui.call("Page.enable")
    ui.call("Runtime.enable")
    ui.call("Fetch.enable", patterns=[dict(urlPattern="http*", requestStage="Request")])
    ui.resize(1440, 960)
    ui.call("Page.navigate", url="file:///review.html")
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if ui.evaluate("return document.readyState==='complete' && !!q('#catalog button')"):
            break
        time.sleep(.1)
    else:
        raise RuntimeError("unrendered review")
    for width, height in [(1440, 960), (1120, 850), (768, 960), (390, 844)]:
        ui.resize(width, height)
        result["layout"][width] = ui.evaluate("""
          await wait()
          return {overflow:document.documentElement.scrollWidth-innerWidth,
            clipped:all('h1,h2,h3,h4,button,.caption').filter(
              e=>e.clientWidth>0&&e.scrollWidth-e.clientWidth>1).length,
            pairs:all('#catalog button').length, drawn:digest().map(d=>d.count)}
        """)
        ui.capture(str(width))
    ui.resize(1440, 960)
    result["filters"] = ui.evaluate(FILTERS)
    ui.evaluate("click('#probes');await wait()")
    ui.capture("diagnostics")
    ui.evaluate("click('#probe button');await wait()")
    result["steps"] = [ui.evaluate(CHECK_STATES.replace("FAMILY", str(f))) for f in range(1, 7)]
    result["camera"] = ui.evaluate(CAMERA)
    ui.capture("expected")
    ui.evaluate("q('#logic').parentElement.scrollIntoView();await wait()")
    ui.capture("details")
    result.update(exceptions=ui.exceptions, blocked_requests=ui.requests)
    with Path("result.json").open("x", encoding="utf8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    check(ui.exceptions == ui.requests == 0, "unexpected browser event")
    check(all(r["overflow"] <= 0 and r["clipped"] == 0 and r["pairs"] == 36
              and all(d > 0 for d in r["drawn"]) for r in result["layout"].values()), "layout")
    check(result["filters"]["valid"] and result["filters"]["diagnostic"] == 120, "filters or probes")
    check(all(r["steps"] == 180 and not r["errors"] for r in result["steps"]), "case or state rendering")
    camera = result["camera"]
    if camera:
        check(camera["prev"] and camera["intents"] and camera["base"][0] == camera["base"][1],
              "parent, intent or opening view")
        check(len(camera["original"]) == 2 and camera["original"] == camera["reset"]
              and camera["original"] != camera["side"] != camera["zoomed"]
              and camera["original"] != camera["overlay"], "camera or reference lines")
    print("Review passed", result["browser"], "36 pairs, 1080 states", flush=True)


def isolated(executable):
    check(Path(__file__) == Path("/check.py") and Path.cwd() == Path("/evidence")
          and os.getpid() == 2 and not Path("/dev/nvidia0").exists(), "missing isolation")
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    spec = importlib.util.spec_from_file_location("browser09", adapter(Path("/test.py")))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    ui = module.Browser(executable)
    try:
        verify(ui)
    finally:
        ui.close()


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) == 1:
        launch()
    elif len(sys.argv) == 3 and sys.argv[1] == "--candidate":
        launch(sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == "--isolated":
        isolated(sys.argv[2])
    else:
        raise SystemExit("usage: /usr/bin/python3 -I -B experiments/foundation10_p02_results/view_p02_browser.py")
