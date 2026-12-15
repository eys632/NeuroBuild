"""Run from the source root with /usr/bin/python3 -I -B browser09b.py PHASE2/index.html.

No listener or public profile. Only the specified review document and the pinned
Chromium adapter are mounted read-only alongside the inspection script.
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

BASE_SHA = "b83465ea1a18ce15f454231b01225a5940d62e633cf12863784ea695e2a5d494"


def check(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def adapter(path):
    check(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1
          and hashlib.sha256(path.read_bytes()).hexdigest() == BASE_SHA, "unexpected browser adapter")
    return path


def launch(source):
    script = Path(__file__).absolute()
    base = adapter(script.parent.parent / "foundation09/browser09.py")
    phase = script.parents[2] / "runtime/foundations/09b/s09b-20261215-p01/phase2"
    html = Path(source).absolute()
    check(script.resolve(strict=True) == script and script.stat().st_nlink == 1
          and html == phase / "index.html" and html.resolve(strict=True) == html
          and html.is_file() and html.stat().st_nlink == 1, "expected local phase2/index.html")
    browser = Path(shutil.which("google-chrome", path="/usr/bin:/usr/local/bin")
                   or "/usr/bin/chromium").resolve(strict=True)
    if browser.name == "google-chrome":
        browser = browser.with_name("chrome")
    check(browser.is_file() and (browser.is_relative_to("/usr") or browser.is_relative_to("/opt")),
          "expected system Chromium")
    folder = phase / "browser"
    check(folder.resolve() == folder, "linked browser directory")
    folder.mkdir(mode=0o700, exist_ok=True)
    output = folder / ("viewer-" + uuid.uuid4().hex)
    output.mkdir(mode=0o700)
    print(output, flush=True)
    for name in ("tmp", "profile", "home", "cache", "config", "data", "run", "crashes"):
        (output / name).mkdir(mode=0o700)
    args = ["/usr/bin/bwrap", "--unshare-all", "--die-with-parent", "--clearenv",
            "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "HOME", "/evidence/home",
            "--setenv", "LANG", "C.UTF-8", "--setenv", "TMPDIR", "/tmp",
            "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib",
            "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/bin", "/bin"]
    if not browser.is_relative_to("/usr"):
        args += ["--ro-bind", str(browser.parent), str(browser.parent)]
    for path in ("/etc/fonts", "/etc/ld.so.cache", "/etc/nsswitch.conf", "/etc/localtime"):
        args += ["--ro-bind-try", path, path]
    args += ["--dev", "/dev", "--proc", "/proc",
             "--bind", str(output), "/evidence", "--bind", str(output / "tmp"), "/tmp",
             "--ro-bind", str(html), "/review.html", "--ro-bind", str(base), "/test.py",
             "--ro-bind", str(script), "/supplement.py", "--chdir", "/evidence", "--",
             "/usr/bin/python3", "-I", "-B", "/supplement.py", "--inside", str(browser)]
    env = dict(PATH="/usr/bin:/bin", HOME=str(output / "home"), TMPDIR=str(output / "tmp"), LANG="C.UTF-8")
    subprocess.run(args, env=env, check=True, stdin=subprocess.DEVNULL, timeout=110)


# Assertions are derived from the local report data without transmitting any response or case text.
FILTERS = """
const cases = JSON.parse(q('#review-data').textContent).cases;
const rowIds = () => all('#case-rows tr').map(row=>row.dataset.case);
const matches = pred => JSON.stringify(cases.filter(pred).map(c=>c.id))===JSON.stringify(rowIds());
const counts = {}, checks = [];
for (const [value,pred] of Object.entries({
  pass:a=>a.success, fail:a=>!a.success, unreached:a=>!a.reached,
  initial:a=>a.reached && !a.steps[0].success, edited:a=>a.steps[0].success && !a.success
})) {
  choose('#filter',value); checks.push(matches(c=>pred(c.arms.B)));
  counts[value]=rowIds().length;
}
choose('#filter','all');
for (const seed of new Set(cases.map(c=>c.seed))) {
  choose('#seed',String(seed)); checks.push(matches(c=>c.seed===seed));
}
choose('#seed','all');
for(const [index,cohort] of [[2,'new'],[3,'old']]) {
  click('#cohorts button:nth-child('+index+')'); checks.push(matches(c=>c.cohort===cohort));
  counts[cohort]=rowIds().length;
}
click('#cohorts button:first-child');
const term=cases[0].terms[0].term;
q('#query').value=term; q('#query').dispatchEvent(new Event('input'));
checks.push(rowIds().length>0 && cases.filter(c=>c.terms.some(t=>t.term===term)).every(c=>rowIds().includes(c.id)));
q('#query').value='--no-such-item--'; q('#query').dispatchEvent(new Event('input'));
checks.push(!rowIds().length && !q('#no-match').hidden);
click('#clear'); checks.push(matches(()=>true));
click('#scores'); await wait();
const score=q('#totals .score-primary b').textContent;
checks.push(score===counts.pass+' / '+cases.length+'건' &&
  all('#totals table').every(table=>[...table.tBodies[0].rows].reduce((n,r)=>n+Number(r.cells[1].textContent),0)===cases.length));
return {counts,score,tables:all('#totals table').length,valid:checks.every(Boolean),size:cases.length}
"""

STEPS = """
const cases=JSON.parse(q('#review-data').textContent).cases;
const rows=all('#case-rows tr');
const result={cases:0, terms:0, steps:0, generated:0, missing:0, unreached:0, invalid:0,
  failed:0, metrics:0, errors:0, definitions:0};
const test=ok=>{if(!ok)result.errors++};
click('#modes button:nth-child(3)');
for(const c of cases) {
  rows.find(row=>row.dataset.case===c.id).querySelector('.case-text').click();
  const a=c.arms.B;
  result.cases++;
  const terms=all('#admission span').map(n=>n.textContent);
  test(c.terms.every(t=>terms.includes(t.term) && t.witnesses.every(w=>
    w.reasons.every(reason=>q('#admission').textContent.includes(reason)))));
  result.terms+=c.terms.length;
  test(all('#history tbody tr').length===a.steps.length && all('#track button').length===a.steps.length);
  test(q('#finding').textContent.includes(a.reason) || a.success);
  const defs=all('#dimensions .card:first-child .dimension');
  test(defs.length===Object.keys(a.definitions).length);
  for(const [k,v] of Object.entries(a.definitions)) {
    const d=defs.find(node=>node.querySelector('p').textContent===v &&
      node.querySelector('code').textContent.startsWith(k+' = '+(a.expressions[k]??'식 없음')));
    test(d); result.definitions++;
  }
  for(const [i,s] of a.steps.entries()) {
    q('#track').children[i].click();
    result.steps++;
    test(q('#step').value===s.id && q('#track').children[i].getAttribute('aria-pressed')==='true');
    const mesh=Object.keys(s.meshes).length>0;
    if (mesh) result.generated++; else result.missing++;
    if (!s.reached) result.unreached++;
    if (!s.success && s.reached) result.failed++;
    if (s.kind==='invalid') result.invalid++;
    test(q('#left canvas').hidden===!mesh && !!q('#left .blank strong')===!mesh);
    test(q('#left .badge').classList.contains(!s.reached?'na':s.success?'pass':'fail'));
    if (!s.reached) test(!mesh && q('#left .blank strong')?.textContent.includes('미도달'));
    if (s.kind==='invalid' && s.success) test(!mesh && q('#left .blank strong')?.textContent.includes('정상 거부'));
    const ref=c.arms.ref.steps[i];
    test(ref.id===s.id && q('#right .tag').classList.contains('ref') &&
      q('#right canvas').hidden===!Object.keys(ref.meshes).length);
    const table=all('#measurements .measure:first-child details .metrics tbody tr');
    test(table.length===s.metrics.length);
    result.metrics+=s.metrics.length;
    test(table.every((r,j)=>r.cells[0].textContent.startsWith(s.metrics[j].label) &&
      r.classList.contains('fail')===(s.metrics[j].ok===false)));
  }
}
await wait();return result
"""

CAMERA = """
const cases=JSON.parse(q('#review-data').textContent).cases;
const hasMesh=s=>s.kind==='valid' && Object.keys(s.meshes).length;
const both=(c,k)=>hasMesh(c.arms[k].steps[0]) && c.arms[k].steps.some(s=>s.id==='xy' && hasMesh(s));
const c=cases.find(c=>both(c,'B')) || cases.find(c=>both(c,'ref'));
const model=!!both(c,'B');
const select=c=>all('#case-rows tr').find(row=>row.dataset.case===c.id).querySelector('.case-text').click();
select(c);click('#modes button:first-child');
click(model?'#choose-arm button:first-child':'#choose-arm button:last-child');
choose('#step','xy');click('#restore');await wait();const initial=digest();
click('[data-view=side]');await wait();const side=digest();
click('#in');await wait();const zoom=digest();
click('#restore');await wait();const restored=digest();
choose('#step','start');await wait();const start=digest();
click('#next-step');await wait();const changed=digest();
choose('#step','xy');click('#modes button:nth-child(2)');await wait();
const prior=digest(),parent=q('#left .caption h4').textContent===c.arms.ref.steps.find(s=>s.id==='x').label;
const pair=cases.find(c=>cases.some(o=>o.seed===c.seed && o.group===c.group && o.side!==c.side));
let paired=null;
if(pair){select(pair);click('#modes button:nth-child(4)');await wait();paired=all('#requests>p').length===2}
select(c);click('#modes button:nth-child(3)');choose('#step','xy');await wait();
return {model,initial,side,zoom,restored,start,changed,prior,parent,paired,
  baseline:q('#right .tag').classList.contains('ref'),measurements:all('#measurements .metrics tbody tr').length}
"""

ABSENT = """
const cases=JSON.parse(q('#review-data').textContent).cases;
const steps=cases.flatMap(c=>c.arms.B.steps.map(s=>({c,s})));
const sample=steps.find(({s})=>!s.reached) || steps.find(({s})=>!Object.keys(s.meshes).length);
if(!sample)return null;
const {c,s}=sample;
all('#case-rows tr').find(row=>row.dataset.case===c.id).querySelector('.case-text').click();
choose('#step',s.id);await wait();
return {unreached:!s.reached,empty:q('#left canvas').hidden && q('#left .blank').clientHeight>0,
  explanation:!!q('#left .blank strong')?.textContent, reference:!!q('#right .tag.ref')}
"""


def inspect(ui):
    result = dict(browser=ui.call("Browser.getVersion")["product"], gpu=False, network=False,
                  file=hashlib.sha256(Path("/review.html").read_bytes()).hexdigest(), layout={})
    target = ui.call("Target.createTarget", url="about:blank")["targetId"]
    ui.session = ui.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
    ui.call("Page.enable")
    ui.call("Runtime.enable")
    ui.call("Fetch.enable", patterns=[dict(urlPattern="http*", requestStage="Request")])
    ui.resize(1440, 960)
    ui.call("Page.navigate", url="file:///review.html")
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if ui.evaluate("return document.readyState==='complete' && !!q('#case-rows tr')"):
            break
        time.sleep(.1)
    else:
        raise RuntimeError("missing rendered case list")
    for width, height in ((1440, 960), (1120, 850), (768, 960), (390, 844)):
        ui.resize(width, height)
        result["layout"][width] = ui.evaluate("""
          await wait();return {overflow:document.documentElement.scrollWidth-innerWidth,
          clipped:all('h1,h2,h3,h4,button,.case-text,.caption,.panel-head').filter(
            e=>e.clientWidth>0 && e.scrollWidth-e.clientWidth>1).length,
          cases:all('#case-rows tr').length, visible:digest().filter(x=>x.count>180).length,
          drawing:all('.canvas-wrap').map(c=>[c.clientWidth,c.clientHeight])}
          """)
        ui.capture(str(width))
    result["mobile"] = ui.evaluate("""
      click('#open-cases');await wait();
      const open=q('#rail').clientWidth>0 && all('#case-rows tr').length>0;
      click('#case-rows tr .case-text');await wait();
      const closed=q('#rail').clientWidth===0 && q('#case-rows tr:first-child').classList.contains('selected');
      choose('#step','x');await wait();
      return {open,closed,step:q('#step').value==='x' && q('#track').children[1].getAttribute('aria-pressed')==='true'}
      """)
    ui.resize(1440, 960)
    result["filters"] = ui.evaluate(FILTERS)
    ui.capture("scores")
    ui.evaluate("click('#close-scores');await wait()")
    result["steps"] = ui.evaluate(STEPS)
    result["camera"] = ui.evaluate(CAMERA)
    ui.capture("baseline")
    ui.evaluate("q('#dimensions').parentElement.scrollIntoView();scrollBy(0,-82);await wait()")
    ui.capture("measurements")
    ui.evaluate("scrollTo(0,0);await wait()")
    result["absence"] = ui.evaluate(ABSENT)
    if result["absence"]:
        ui.capture("absence")
    result.update(exceptions=ui.exceptions, blocked_requests=ui.requests)
    with Path("result.json").open("x", encoding="utf8") as out:
        json.dump(result, out, ensure_ascii=False, indent=2)
    check(ui.exceptions == ui.requests == 0, "unexpected browser event")
    check(all(x["overflow"] <= 0 and x["clipped"] == 0 and x["cases"] == 21 and x["visible"] > 0
              for x in result["layout"].values()) and all(result["mobile"].values()), "review layout")
    f = result["filters"]
    check(f["valid"] and f["size"] == 21 and f["tables"] == 2, "filters or scores")
    s = result["steps"]
    check(s["cases"] == 21 and s["errors"] == 0 and s["terms"] >= s["cases"] and s["steps"] > 21 and
          s["steps"] == s["generated"] + s["missing"] and s["definitions"] >= s["cases"], "step display")
    if s["missing"]:
        a = result["absence"]
        check(a and a["empty"] and a["explanation"] and a["reference"]
              and (not s["unreached"] or a["unreached"]), "absent solids")
    c = result["camera"]
    check(c["parent"] and c["paired"] and c["baseline"] and c["measurements"] > 0, "comparison views")
    check(len(c["initial"]) == 2 and c["initial"] == c["restored"]
          and c["start"][0] == c["start"][1] and c["changed"][0] == c["start"][0]
          and c["prior"][0] == c["changed"][1] and c["prior"][1] == c["initial"][1],
          "shared view, parent, reset")
    for i in (0, 1):
        check(c["initial"][i]["count"] > 180 and c["initial"][i] != c["side"][i]
              and c["side"][i] != c["zoom"][i], "camera interaction")
    print("Viewer checks passed", result["browser"], s, flush=True)


def inside(executable):
    check(Path(__file__) == Path("/supplement.py") and Path.cwd() == Path("/evidence")
          and os.getpid() == 2 and not Path("/dev/nvidia0").exists(), "missing browser namespace")
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    # Reuse the original seccomp, software-only flags, CDP pipe, and owned-process cleanup.
    spec = importlib.util.spec_from_file_location("study09_browser", adapter(Path("/test.py")))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    browser = module.Browser(executable)
    try:
        inspect(browser)
    finally:
        browser.close()


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) == 2:
        launch(sys.argv[1])
    elif len(sys.argv) == 3 and sys.argv[1] == "--inside":
        inside(sys.argv[2])
    else:
        raise SystemExit("usage: /usr/bin/python3 -I -B experiments/foundation09b/browser09b.py PHASE2/index.html")
