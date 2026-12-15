"""Operator wrapper. Only an explicitly authorized, bounded run may send requests."""
from datetime import datetime
from pathlib import Path
import os
import resource
import sys
import time
import threading
import uuid

from compat09 import LAB, encode, digest
from linux09 import _directory, _read_json
import live09
from seal09 import FILE, sha
import session09 as study


def cpu():
    ticks = list(map(int,Path('/proc/stat').read_text().splitlines()[0].split()[1:9]))
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return dict(total=sum(ticks),idle=ticks[3]+ticks[4],load=os.getloadavg(),
                parent=time.process_time(),children=r.ru_stime+r.ru_utime)


def sample(phase, pid=None):
    rows = live09.gpu_rows('gpu','uuid,index,memory.used,utilization.gpu')
    devices = {u:dict(index=int(i),mib=int(m),util=int(g)) for u,i,m,g in rows}
    own = live09.allocations(pid) if pid else []
    return dict(at=time.time(),phase=phase,cpu=cpu(),devices=devices,owned=own)


class Monitor:
    def __init__(self, path, phase, proc):
        self.path, self.phase, self.proc = path,phase,proc
        self.done = threading.Event()
        self.fault = None
        self.worker = threading.Thread(target=self.watch,daemon=True)

    def watch(self):
        try:
            with (self.path/(self.phase+'.jsonl')).open('xb',buffering=0) as out:
                while True:
                    pid = self.proc.pid if self.proc else None
                    out.write(encode(sample(self.phase,pid))+b'\n')
                    if self.done.wait(.5 if self.phase=='pilot' else 5):
                        break
                os.fsync(out.fileno())
        except BaseException as exc:
            self.fault = exc
            if self.proc:
                live09.stop_owned(self.proc,self.path)
            print('monitor stopped',repr(exc),flush=True)

    def __enter__(self):
        study.record(self.path/(self.phase+'-start.json'),sample(self.phase))
        self.worker.start()
        return self

    def __exit__(self,typ,val,tb):
        self.done.set()
        self.worker.join()
        study.record(self.path/(self.phase+'-end.json'),sample(self.phase))
        if self.fault:
            raise self.fault


def execute(window,mode):
    study.ensure(study.within(window) and sha(FILE)==window['sha256'],'window or seal')
    frozen = _read_json(FILE)
    rid = frozen['id']
    root = LAB/'runs'/rid
    study.ensure(rid==window['run'] and live09.config()==frozen['environment']['service'],'assignment')
    study.ensure(live09.config()['CUDA_VISIBLE_DEVICES']==window['device'],'UUID mismatch')
    with study.lease(LAB/'ops'/'lock'):
        here = _directory(LAB/'ops'/uuid.uuid4().hex)
        print(here,flush=True)
        study.record(here/'execution.json',dict(window=window,mode=mode,pid=os.getpid(),
                    start=study.clock(),program=sha(Path(__file__).resolve()),
                    vocabulary=sha(LAB/'preflight-vocab/lexical.json')))
        if mode in ('first','resume'):
            study.ensure((root/'collector').exists()==(mode=='resume'),'collection state')
            study.ensure(not (root/'primary').exists(),'evaluation started')
            study.ensure(live09.listener() is None,'service already running')
            study.record(here/'before.json',sample('before'))
            proc = live09.launch(here)
            try:
                with Monitor(here,'pilot',proc):
                    study.ensure(live09.listener()==proc.pid and study.within(window),'pilot identity')
                    live09.smoke()
                    baseline = live09.observe(proc.pid)
                    study.ensure(baseline and live09.guard(),'separation')
                    study.record(here/'baseline.json',baseline)
                with Monitor(here,'collect',proc):
                    study.ensure(live09.listener()==proc.pid and live09.guard(),'preflight')
                    study.collect(window,create=mode=='first')
            finally:
                live09.stop_owned(proc,here)
                study.record(here/'after.json',sample('after'))
        for name in ('primary','replay'):
            if (root/name/'summary.json').exists():
                study.ensure(mode=='evaluate','unexpected previous phase')
                continue
            print('stage',name,study.clock(),flush=True)
            with Monitor(here,name,None):
                print(study.evaluate(name,window),flush=True)
        primary,replay = [_read_json(root/x/'summary.json') for x in ('primary','replay')]
        study.ensure(primary['stable']==replay['stable'],'review difference')
        study.record(here/'done.json',dict(end=study.clock(),stable=primary['stable']))


if __name__=='__main__':
    if len(sys.argv)!=3 or sys.argv[1] not in ('first','resume','evaluate'):
        raise SystemExit('Authorization required. Specify first, resume or evaluate and local window filename.')
    name = sys.argv[2]
    study.ensure(Path(name).name==name and name.endswith('.json'),'window filename')
    execute(_read_json(LAB/'ops'/name),sys.argv[1])
