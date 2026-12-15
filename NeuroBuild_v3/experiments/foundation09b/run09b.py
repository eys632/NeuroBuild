"""Operator-only second phase. A sealed one-shot collector, followed by two offline CAD passes."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import datetime, timedelta
import os
from pathlib import Path
import sys
import time

from phase09b import (BASE, ROOT, PHASE, BUDGET_SHA, KST, encode, parse, read, require, sha,
                      private, inputs, folder, ledger, grade, publish, save, stamp, exclusive)
import live09 as original
import run_study09 as monitor
from linux09 import cad_paths
from seal09 import sha as file_sha


def equipment(frozen):
    env = frozen['environment']
    cfg = original.config()
    require(cfg==env['service'] and cfg['CUDA_VISIBLE_DEVICES']==env['hardware']['uuid']
            and cfg['OLLAMA_HOST']==f'{original.HOST}:{original.PORT}', 'assignment mismatch')
    require(cfg['OLLAMA_VULKAN']=='0' and not any(Path(cfg['VK_DRIVER_FILES']).iterdir()),
            'Vulkan isolation')
    original.cuda_only()
    python, libs = cad_paths()
    require(Path(python)==BASE/'tools/freecad/usr/bin/python' and
            libs==[str(BASE/'tools/freecad/usr/lib')], 'changed CAD paths')
    for name, fingerprint in env['tools'].items():
        require(file_sha(BASE/name)==fingerprint,'tool drift '+name)
    return cfg


def adapter():
    live = private('live09')
    # The assignment and installation remain pinned. All writable directories belong to phase 2.
    live.LAB = ROOT
    live.config = original.config
    live._directory = folder
    live._publish = publish
    return live


def check_service(live, proc, runner=None):
    require(proc.poll() is None and live.listener()==proc.pid, 'owned service missing')
    live.discovery(proc.pid)
    live.identity(proc.pid)
    sample = live.observe(proc.pid)
    require(sample and (runner is None or sample['runner']==runner), 'unverified GPU allocation')
    return sample


def resources(name, pid=None):
    sample = monitor.sample(name,pid)
    mem = {k:int(v.split()[0]) for k,v in (line.split(':',1)
            for line in Path('/proc/meminfo').read_text().splitlines()) if k in ('MemTotal','MemAvailable')}
    sample.update(kst=stamp(), ram_used_kib=mem['MemTotal']-mem['MemAvailable'])
    return sample


def allowed(window):
    return (window['run']==PHASE and window['exclusive'] is True and window['budget']==BUDGET_SHA and
            datetime.fromisoformat(window['start'])<=datetime.now(KST)<datetime.fromisoformat(window['end']))


def dispatch(root, window, live, proc, baseline, frozen, targets):
    transport, args = ledger(frozen,targets)
    runner = baseline['runner']

    def guard():
        return allowed(window) and check_service(live,proc,runner) is not None

    def exchange(raw):
        samples = []
        with ThreadPoolExecutor(max_workers=1) as pool:
            task = pool.submit(transport._exchange,raw)
            try:
                while not task.done():
                    obs = live.observe(proc.pid)
                    require(obs and obs['runner']==runner,'runner changed')
                    samples.append(dict(at=obs['at'],gpu=obs['gpu'],runner=runner,runner_mib=obs['runner_mib']))
                    try:
                        task.result(timeout=1)
                    except TimeoutError:
                        pass
                return task.result()
            except BaseException:
                live.stop_owned(proc,root)
                raise
            finally:
                save(root/(sha(raw)+'.json'),dict(samples=samples,at=stamp()))

    with transport.Collector(*args,guard=guard,exchange=exchange,create=True) as data:
        for key, entry in targets.items():
            reply = data.call(key,entry['packet'])
            check_service(live,proc,runner)
            print(stamp(),key,reply['stage'],reply['output'],flush=True)
        save(root/'complete.json',data.summary())


def collect(window):
    fresh = not any((ROOT/name).exists() for name in ('service','collector','pilot','primary','replay'))
    require(fresh,'prior attempt present, never repeat the pilot or dispatch')
    frozen, targets = inputs()
    config = equipment(frozen)
    live = adapter()
    require(allowed(window) and config['CUDA_VISIBLE_DEVICES']==window['device'], 'window or UUID')
    require(live.listener() is None, 'existing service')
    root = folder(ROOT/'service')
    before = resources('before')
    require(len(before['devices'])==2 and window['device'] in before['devices'], 'inventory')
    save(root/'before.json',before)
    print(stamp(),'before',before['devices'],flush=True)
    proc = live.launch(root)
    try:
        with monitor.Monitor(root,'pilot',proc):
            require(allowed(window) and live.listener()==proc.pid,'pilot identity')
            require(not live.get('ps',proc.pid)['models'], 'unexpected resident model')
            save(root/'discovery.json',dict(at=stamp(),pid=proc.pid,entry=live.discovery(proc.pid)))
            # Use the original smoke payload and in-flight verification. No fallback to a new daemon.
            live.launch = lambda _: require(False, 'lost primary service')
            live.smoke()
            baseline = check_service(live,proc)
            save(root/'baseline.json',baseline)
            save(root/'loaded.json',resources('loaded',proc.pid))
            print(stamp(),'baseline',baseline['gpu'],baseline['ps']['digest'],
                  baseline['ps']['context_length'],flush=True)
        with monitor.Monitor(root,'collect',proc):
            dispatch(root,window,live,proc,baseline,frozen,targets)
    finally:
        live.stop_owned(proc,root)
        save(root/'after.json',resources('after'))
    require(live.listener() is None and not live.allocations(proc.pid),'service cleanup')
    print(stamp(),'service released',flush=True)


def release():
    import fcntl
    start = resources('release')
    time.sleep(3)
    end = resources('end')
    a,b = start['cpu'],end['cpu']
    cpu = 100*(1-(b['idle']-a['idle'])/(b['total']-a['total']))
    baseline = parse(read(ROOT/'service/baseline.json'))
    pids = [baseline['runner'], baseline['serve']]
    require(original.listener() is None and not any(Path('/proc',str(pid)).exists() for pid in pids),
            'owned process remains')
    for i in range(2):
        fd = os.open(BASE/f'.cad-slot-{i}',os.O_RDONLY|os.O_NOFOLLOW)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        finally:
            os.close(fd)
    save(ROOT/'released.json',dict(start=start,end=end,cpu_pct=cpu,pids_gone=pids,cad_slots_free=2))
    print(end['kst'],'release',end['devices'],cpu,end['ram_used_kib'],flush=True)


def main(mode):
    window = parse(read(ROOT/'window.json'))
    require(allowed(window),'window closed')
    if mode=='first':
        collect(window)
    elif mode!='evaluate':
        raise ValueError('unknown mode')
    for phase in ('primary','replay'):
        if (ROOT/phase/'summary.json').exists():
            continue
        require(allowed(window),'window ended')
        trace = folder(ROOT/('monitor-'+str(time.time_ns())))
        with monitor.Monitor(trace,phase,None):
            grade(phase)
    a,b = [parse(read(ROOT/p/'summary.json')) for p in ('primary','replay')]
    require(a['stable']==b['stable'] and a['items_sha256']==b['items_sha256'], 'replay mismatch')
    release()


if __name__=='__main__':
    with exclusive():
        if sys.argv[1:]==['check']:
            frozen, targets = inputs()
            print(len(targets),equipment(frozen)['CUDA_VISIBLE_DEVICES'],stamp())
        elif len(sys.argv)==3 and sys.argv[1]=='begin':
            require(not (ROOT/'window.json').exists() and sys.argv[2]==original.config()['CUDA_VISIBLE_DEVICES'],
                    'prior schedule or device drift')
            start = datetime.now(KST)
            window = dict(run=PHASE,exclusive=True,device=sys.argv[2],budget=BUDGET_SHA,
                          start=start.isoformat(),end=(start+timedelta(minutes=20)).isoformat())
            save(ROOT/'window.json',window)
            print(window)
        elif sys.argv[1:] in (['first'],['evaluate']):
            main(sys.argv[1])
        else:
            raise SystemExit('Explicit authorization required. No automatic execution.')
