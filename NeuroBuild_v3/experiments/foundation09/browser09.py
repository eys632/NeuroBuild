"""Open one review file in an offline Chromium namespace. No HTTP listener or model.
Run /usr/bin/python3 -I -B browser09.py <review.html> from the source root.
"""
import base64
import ctypes as ct
import errno
import hashlib
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import time
import uuid


def check(value, reason):
    if not value:
        raise RuntimeError(reason)


def launch(source):
    script = Path(__file__).absolute()
    lab = script.parents[2] / "runtime/foundations/09"
    html = Path(source).absolute()
    check(script.resolve() == script and lab.resolve() == lab and html.is_relative_to(lab)
          and html.resolve(strict=True) == html and html.suffix == ".html"
          and html.is_file() and html.stat().st_nlink == 1, "unsafe review file")
    browser = Path(shutil.which("google-chrome", path="/usr/bin:/usr/local/bin")
                   or "/usr/bin/chromium").resolve(strict=True)
    if browser.name == "google-chrome":
        browser = browser.with_name("chrome")
    check(browser.is_file() and (browser.is_relative_to("/usr") or browser.is_relative_to("/opt")),
          "expected system Chromium")
    folder = lab / "browser"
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
             "--ro-bind", str(html), "/review.html", "--ro-bind", str(script), "/test.py",
             "--chdir", "/evidence", "--", "/usr/bin/python3", "-I", "-B", "/test.py", "--inside", str(browser)]
    env = dict(PATH="/usr/bin:/bin", HOME=str(output / "home"), TMPDIR=str(output / "tmp"), LANG="C.UTF-8")
    subprocess.run(args, env=env, check=True, stdin=subprocess.DEVNULL, timeout=90)


class Predicate(ct.Structure):
    _fields_ = [("arg", ct.c_uint), ("op", ct.c_uint), ("a", ct.c_uint64), ("b", ct.c_uint64)]


def isolate(write_fd):
    os.dup2(write_fd, 4, inheritable=True)
    os.close(write_fd)
    lib = ct.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = ct.c_void_p
    ctx = ct.c_void_p(lib.seccomp_init(0x7fff0000))
    check(ctx and ct.CDLL(None).prctl(38, 1, 0, 0, 0) == 0, "no_new_privs")
    try:
        for name in (b"socket", b"socketpair"):
            code = lib.seccomp_syscall_resolve_name(name)
            for family in (2, 10, 17):  # INET, INET6, PACKET
                predicate = Predicate(0, 4, family, 0)
                check(code >= 0 and lib.seccomp_rule_add_array(ctx, 0x50000 | errno.EPERM, code, 1,
                      ct.byref(predicate)) == 0, "seccomp rule")
        check(lib.seccomp_load(ctx) == 0, "seccomp load")
    finally:
        lib.seccomp_release(ctx)


class Browser:
    def __init__(self, executable):
        check(Path.cwd() == Path("/evidence") and Path(__file__) == Path("/test.py") and os.getpid() == 2
              and not Path("/dev/nvidia0").exists() and Path("/review.html").is_file(), "namespace missing")
        env = dict(PATH="/usr/bin:/bin", LANG="C.UTF-8", HOME="/evidence/home", XDG_CACHE_HOME="/evidence/cache",
                   XDG_CONFIG_HOME="/evidence/config", XDG_DATA_HOME="/evidence/data", XDG_RUNTIME_DIR="/evidence/run",
                   TMPDIR="/tmp", TMP="/tmp", TEMP="/tmp", CUDA_VISIBLE_DEVICES="", LIBGL_ALWAYS_SOFTWARE="1",
                   DBUS_SESSION_BUS_ADDRESS="unix:path=/evidence/run/bus",
                   DBUS_SYSTEM_BUS_ADDRESS="unix:path=/evidence/run/bus")
        flags = """--headless=new --enable-automation --remote-debugging-pipe
            --disable-gpu --disable-gpu-compositing --disable-gpu-rasterization --disable-webgl
            --disable-software-rasterizer --disable-dev-shm-usage --renderer-process-limit=2
            --disable-background-networking --disable-breakpad --disable-crash-reporter
            --disable-client-side-phishing-detection --no-first-run --disable-sync
            --no-default-browser-check --disable-domain-reliability --disable-extensions
            --disable-component-update --disable-default-apps --disable-translate --no-proxy-server
            --disable-features=OptimizationHints,MediaRouter,Translate,AutofillServerCommunication
            --user-data-dir=/evidence/profile --disk-cache-dir=/evidence/cache
            --crash-dumps-dir=/evidence/crashes""".split()
        child, self.write = os.pipe()
        self.read, out = os.pipe()
        check((child, self.write) == (3, 4), "dedicated CDP pipe required")
        self.executable = Path(executable)
        with Path("browser.log").open("xb") as log:
            self.proc = subprocess.Popen([executable, *flags, "--host-resolver-rules=MAP * ~NOTFOUND", "about:blank"],
                env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, pass_fds=(3, 4, out),
                preexec_fn=lambda: isolate(out), start_new_session=True)
        os.close(child)
        os.close(out)
        self.buf, self.calls, self.session = b"", 0, None
        self.exceptions = self.requests = 0

    def send(self, method, params=None):
        self.calls += 1
        msg = dict(id=self.calls, method=method, params=params or {})
        if self.session and not method.startswith("Browser."):
            msg["sessionId"] = self.session
        data = json.dumps(msg, separators=(",", ":")).encode() + b"\x00"
        while data:
            data = data[os.write(self.write, data):]
        return self.calls

    def call(self, method, **params):
        token = self.send(method, params)
        end = time.monotonic() + 25
        while True:
            while b"\x00" not in self.buf:
                check(select.select([self.read], [], [], max(0, end-time.monotonic()))[0], "CDP timeout")
                chunk = os.read(self.read, 131072)
                check(chunk, "browser closed unexpectedly")
                self.buf += chunk
            raw, self.buf = self.buf.split(b"\x00", 1)
            msg = json.loads(raw)
            if msg.get("method") == "Fetch.requestPaused":
                self.requests += 1
                self.send("Fetch.failRequest", dict(requestId=msg["params"]["requestId"],
                                                    errorReason="BlockedByClient"))
            if msg.get("method") == "Runtime.exceptionThrown":
                self.exceptions += 1
            check("error" not in msg, "CDP command failed: " + method)
            if msg.get("id") == token:
                return msg["result"]

    def close(self):
        if self.proc.poll() is None:
            try:
                self.send("Browser.close")
            except BrokenPipeError:
                pass
        os.close(self.write)
        os.close(self.read)
        try:
            self.proc.wait(6)
        except subprocess.TimeoutExpired:
            handle = Path("/proc") / str(self.proc.pid)
            if (self.proc.poll() is None and handle.stat().st_uid == os.geteuid()
                    and (handle / "exe").resolve() == self.executable):
                self.proc.terminate()
            self.proc.wait(4)

    def evaluate(self, code):
        expr = """(async()=>{const q=s=>document.querySelector(s), all=s=>[...document.querySelectorAll(s)],
        click=s=>q(s).click(), wait=()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))),
        choose=(s,v)=>{q(s).value=v;q(s).dispatchEvent(new Event('change'))},
        digest=()=>all('canvas:not([hidden])').map(c=>{
          const a=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
          let hash=0,count=0;for(let i=0;i<a.length;i+=32){if(a[i+3])count++;hash=(Math.imul(hash,31)+a[i])|0}
          return {hash,count}
        });""" + code + "})()"
        data = self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        check("exceptionDetails" not in data, "UI inspection failed")
        return data["result"].get("value")

    def capture(self, name):
        data = self.call("Page.captureScreenshot", format="png")["data"]
        Path(name + ".png").write_bytes(base64.b64decode(data))

    def resize(self, width, height):
        self.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                  deviceScaleFactor=1, mobile=width < 700)
        self.evaluate("await wait()")

    def test(self):
        report = dict(browser=self.call("Browser.getVersion")["product"], gpu=False, network=False,
                      file=hashlib.sha256(Path("/review.html").read_bytes()).hexdigest())
        target = self.call("Target.createTarget", url="about:blank")["targetId"]
        self.session = self.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
        self.call("Page.enable")
        self.call("Runtime.enable")
        self.call("Fetch.enable", patterns=[dict(urlPattern="http*", requestStage="Request")])
        self.resize(1440, 960)
        self.call("Page.navigate", url="file:///review.html")
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if self.evaluate("return document.readyState==='complete' && !!q('#case-rows tr')"):
                break
            time.sleep(.1)
        else:
            raise RuntimeError("missing rendered case list")
        report["layout"] = {}
        for width, height in ((1440, 960), (1120, 850), (768, 960), (390, 844)):
            self.resize(width, height)
            layout = self.evaluate("""await wait(); return {overflow:document.documentElement.scrollWidth-innerWidth,
                clipped:all('h1,h2,h3,h4,button,.case-text,.caption,.panel-head').filter(
                e=>e.clientWidth>0 && e.scrollWidth-e.clientWidth>1).length,
                cases:all('#case-rows tr').length,
                drawing:all('.canvas-wrap').map(c=>[c.clientWidth,c.clientHeight])}""")
            report["layout"][width] = layout
            self.capture(str(width))
        self.resize(1440, 960)
        self.evaluate("q('#dimensions').parentElement.scrollIntoView();scrollBy(0,-82);await wait()")
        self.capture("measurements")
        self.evaluate("scrollTo(0,0);await wait()")
        report["model"] = self.evaluate("return !q('#choose-arm').hidden")
        if report["model"]:
            report["arms"] = self.evaluate("""
              const opening=digest().filter(x=>x.count>180).length;
              click('#scores'); await wait();
              const scores=all('#totals .results').length;
              const totals=all('#totals .score-primary').map(e=>e.innerText);
              click('#close-scores'); click('#modes button:nth-child(2)'); await wait();
              const ref=q('#right .tag').classList.contains('ref');
              click('#modes button:nth-child(3)');
              const groups=[];
              for(const k of ['A','B','C','D']){
                all('#choose-arm button').find(b=>b.textContent===k).click();await wait();
                groups.push(q('#left .tag').textContent.startsWith(k)&&q('#choose-right').value!==k)
              }
              const first=all('#case-rows tr').length;
              const seeds=all('#seed option').filter(o=>o.value!=='all');
              choose('#seed',seeds[0].value);await wait();
              const one=all('#case-rows tr').length;
              choose('#seed','all');choose('#filter','Apass');
              const passed=all('#case-rows tr').length;
              const correct=all('#case-rows tr').every(row=>row.querySelector('button.cellsign').classList.contains('pass'))
              choose('#filter','all'); await wait();
              return {opening,scores,totals,ref,groups,first,one,passed,correct,nSeeds:seeds.length}
              """)
            self.evaluate("click('#scores');await wait()")
            self.capture("scores")
            self.evaluate("click('#close-scores');await wait()")
        result = self.evaluate("""click('#modes button'); if(!q('#choose-arm').hidden)click('#choose-arm button:last-child');
          choose('#step','xy');click('#restore');await wait();const initial=digest();
          click('[data-view=side]');await wait();const side=digest();
          click('#in');await wait();const zoom=digest();
          click('#restore');await wait();const restored=digest();
          choose('#step','start');await wait();const start=digest();
          click('#next-step');await wait();const changed=digest();
          click('#modes button:last-child');await wait();
          const pair=q('#requests').querySelectorAll(':scope > p').length===2;
          click('#cohorts button:nth-child(2)');await wait();const n=all('#case-rows tr').length;
          click('#cohorts button:first-child');await wait();
          return {initial,side,zoom,restored,start,changed,pair,newCount:n,
          cases:all('#case-rows tr').length,observations:all('.metrics tbody tr').length}""")
        report["interaction"] = result
        report["invalid"] = self.evaluate("""
          for(const row of all('#case-rows .case-text')){
            row.click()
            if(!q('#step option[value=invalid0]'))continue;
            choose('#step','invalid0');await wait();
            return {absent:all('canvas[hidden]').length,rejected:all('.pane .caption .pass').length,
              reasons:all('.blank strong').length,measurements:all('#measurements .measure').length}
          }
          return null
          """)
        self.capture("invalid")
        if report["model"]:
            report["submitted"] = self.evaluate("""
              const cases=JSON.parse(q('#review-data').textContent).cases;
              const byId=new Map(cases.map(c=>[c.id,c]));
              const rejected=cases.filter(c=>c.arms.B?.rejected);
              const rowFor=c=>all('#case-rows tr').find(row=>row.dataset.case===c.id);
              choose('#filter','rejected'); await wait();
              const rows=all('#case-rows tr');
              const inspect=row=>{
                const source=byId.get(row.dataset.case).arms.B?.rejected;
                if(!source)return false;
                row.querySelector('.case-text').click();
                const entries=all('.rejection .rejected-entry');
                const words=all('.rejected-words span').map(s=>s.textContent);
                return entries.length===source.entries.length && JSON.stringify(words)===JSON.stringify(source.words)
                  && entries.every((node,i)=>node.querySelector('p').textContent===String(source.entries[i].meaning??'기록 없음')
                    && node.querySelector('.submitted').textContent===String(source.entries[i].expression??'기록 없음'))
                  && q('#left .blank strong')?.textContent.includes('G 미전송') && q('#left canvas').hidden
                  && !q('.rejection .formula') && !q('.dimension-target')
              };
              const first=rows.length>0 && inspect(rows[0]);
              await wait();
              const visible=first && q('.rejection').clientHeight>0 && q('#left .blank').clientHeight>0;
              const checked=rows.filter(inspect).length;
              if(rows.length)inspect(rows[0]);
              q('#dimensions').parentElement.scrollIntoView();scrollBy(0,-82);await wait();
              return {assigned:rejected.length,filtered:rows.length,checked,first:!!visible}
            """)
            if report["submitted"]["first"]:
                self.capture("rejected")
            report["expected_dimensions"] = self.evaluate("""
              const cases=JSON.parse(q('#review-data').textContent).cases;
              const result={}, fmt=n=>new Intl.NumberFormat('ko-KR',{maximumFractionDigits:6}).format(n);
              choose('#filter','all');
              for(const key of ['C','D']){
                const candidates=[];
                for(const c of cases) for(const step of c.arms[key].steps) {
                  if(!c.arms.ref.steps.some(s=>s.id===step.id))continue;
                  for(const [name,goal] of Object.entries(step.expectedDimensions||{})){
                    const value=step.dimensions?.[name];
                    if(Number.isFinite(value)&&Number.isFinite(goal))
                      candidates.push({c,step,name,goal,delta:value-goal});
                  }
                }
                const different=candidates.filter(t=>Math.abs(t.delta)>=1e-9);
                const equal=candidates.filter(t=>Math.abs(t.delta)<1e-9);
                const inspect=t=>{
                  if(!t)return null;
                  all('#case-rows tr').find(row=>row.dataset.case===t.c.id).querySelector('.case-text').click();
                  all('#choose-arm button').find(b=>b.textContent===key).click();
                  choose('#step',t.step.id);
                  const panel=all('#dimensions .card:first-child .dimension')
                    .find(d=>d.querySelector('.formula').textContent.startsWith(t.name+' ='));
                  const target=panel?.querySelector('.dimension-target');
                  const expected=target?.querySelector('span')?.textContent.includes(fmt(t.goal));
                  const delta=target?.querySelector('.different')?.textContent.includes(
                    (t.delta>0?'+':'')+(Math.abs(t.delta)<.000001?t.delta.toExponential(3):fmt(t.delta)));
                  return !!(expected && (Math.abs(t.delta)<1e-9 ? target.querySelector('.exact') : delta));
                };
                result[key]={targets:candidates.length,differences:different.length,
                  matchShown:inspect(equal[0]),differenceShown:inspect(different[0])};
                await wait()
              }
              q('#dimensions').parentElement.scrollIntoView();scrollBy(0,-82);await wait();
              return result
            """)
            self.capture("target-difference")
        if not report["model"]:
            # Isolated, display-only placeholders after the reference screenshots.
            # No model calls, model scores, fabricated geometry, or fixture files.
            report["presentation_checks"] = self.evaluate("""
              const data=JSON.parse(q('#review-data').textContent),c=data.cases[0];
              const marker='<em>UI</em>', rejected={words:[marker],entries:[{key:'d',meaning:marker,expression:marker}]};
              const ui={success:false,steps:[{id:'xy',reached:false,dimensions:{d:1},expectedDimensions:{d:2}}],
                        definitions:{d:'UI'}};
              q('#left').replaceChildren();q('#right').replaceChildren();
              review({cases:[{...c,cohort:'old',arms:{A:{...ui,issue:marker},B:{...ui,rejected},
                C:ui,D:ui,ref:c.arms.ref}}],meshes:data.meshes});
              const issue=q('.issue')?.textContent.includes(marker)&&!q('.issue em');
              const noA=!q('.dimension-target');
              choose('#filter','rejected');await wait();
              const words=q('.rejected-words span')?.textContent===marker;
              const text=q('.rejected-entry p')?.textContent===marker&&q('.submitted')?.textContent===marker;
              const inert=!q('.rejection em')&&!q('.rejection .formula')&&!q('.dimension-target');
              const noG=q('#left .blank strong')?.textContent.includes('G 미전송')&&q('#left canvas').hidden;
              const target=['C','D'].every(k=>{
                all('#choose-arm button').find(b=>b.textContent===k).click();
                return q('.dimension-target .different')?.textContent.includes('-1')&&
                       all('.dimension-target').length===1 && !!q('#measurements .metrics')
              });
              return {issue,noA,words,text,inert,noG,target}
            """)
        report.update(exceptions=self.exceptions, blocked_requests=self.requests)
        Path("result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
        check(self.exceptions == self.requests == 0, "unexpected browser event")
        if not report["model"]:
            check(len(report["presentation_checks"]) == 7 and all(report["presentation_checks"].values()),
                  "presentation-only rejection and dimension checks")
        if report["model"]:
            a = report["arms"]
            r = report["submitted"]
            check(r["assigned"] == r["filtered"] == r["checked"] and (not r["assigned"] or r["first"]),
                  "rejected definition display")
            for lane in report["expected_dimensions"].values():
                check(lane["matchShown"] is not False and lane["differenceShown"] is not False,
                      "declared intermediate target or difference")
            check(a["scores"] == 2 and a["ref"] and all(a["groups"]), "model comparison or scores")
            check(a["correct"] and a["one"] * a["nSeeds"] == a["first"], "seed or success filter")
        check(report["invalid"] and all(n == 2 for n in report["invalid"].values()), "invalid edit rendering")
        check(all(x["overflow"] <= 0 and x["clipped"] == 0 for x in report["layout"].values()), "layout overflow")
        check(result["pair"] and result["observations"] > 0 and 0 < result["newCount"] < result["cases"], "filters")
        check(len(result["initial"]) == 2 and result["initial"] == result["restored"]
              and result["start"][0] == result["start"][1]
              and result["changed"][0] == result["start"][0], "camera reset or shared view")
        for i in (0, 1):
            check(result["initial"][i]["count"] > 180 and result["initial"][i] != result["side"][i]
                  and result["side"][i] != result["zoom"][i], "camera interaction")
        print("Viewer checks passed", report["browser"], result["cases"], flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) == 2:
        launch(sys.argv[1])
    elif len(sys.argv) == 3 and sys.argv[1] == "--inside":
        browser = Browser(sys.argv[2])
        try:
            browser.test()
        finally:
            browser.close()
    else:
        raise SystemExit("usage: /usr/bin/python3 -I -B browser09.py REVIEW.html")
