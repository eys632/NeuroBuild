"""Original study 4 CAD jobs. Only the research directory and new observation cases differ."""
import importlib.util
import uuid
from core import HERE,LAB,OLD,save,read,digest
from designs import TASKS,NEW
import checks
import process


def adapted(root):
    assert root.resolve().is_relative_to(LAB)
    # process is imported in this research-only Python interpreter, no file/config changes.
    process.LAB=LAB
    spec=importlib.util.spec_from_file_location('research5_transport',OLD/'bench.py')
    engine=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    engine.TASKS=TASKS
    engine.sequence=checks.sequence
    engine.boundaries=checks.boundaries
    engine.allowed=checks.allowed
    job=engine.job
    source=(OLD/'observe.py').read_bytes().split(b'if __name__ == "__main__":')[0]+(HERE/'readback.py').read_bytes()
    trusted=root/'observer-source.py'
    root.mkdir(parents=True,exist_ok=True)
    if not trusted.exists():
        with trusted.open('xb') as handle:
            handle.write(source)
    assert trusted.read_bytes()==source

    def observe(wd,script,inputs):
        if script!='observe.py' or inputs['expected.json']['case'] not in NEW:
            return job(wd,script,inputs)
        code=uuid.uuid4().hex[:16]
        path=wd/'work'/code
        path.mkdir(parents=True)
        (path/script).write_bytes(source)
        for file,data in inputs.items():
            if isinstance(data,bytes):
                (path/file).write_bytes(data)
            else:
                save(path/file,data)
        assert trusted.read_bytes()==source
        meta=process._launch(path,script,25,{script:trusted})
        save(path/'job.json',meta)
        err=''
        if meta['code'] or not meta['access_ok']:
            err=meta.get('error','exit '+str(meta['code']))
            if (path/'console.log').exists():
                err+=' '+(path/'console.log').read_text(errors='replace')[-180:]
        return code,err
    engine.job=observe
    return engine


def reduced(path,result):
    """Stable fingerprint retaining every decision, state, native hash, metric and mesh."""
    out={}
    for label,item in [*result.get('steps',{}).items(),*((f'bad{i}',v) for i,v in enumerate(result.get('invalid',[])))]:
        value={k:v for k,v in item.items() if k not in ('worker','observer')}
        for mode,file in [('worker','engine-log.json'),('observer','observation.json')]:
            if mode not in item:
                continue
            wd=path/'work'/item[mode]
            job=read(wd/'job.json')
            assert all(digest((wd/f).read_bytes())==h for f,h in job['files'].items())
            if item.get('files') and mode=='worker':
                assert all(digest((wd/f).read_bytes())==h for f,h in item['files'].items())
                assert item['preserved']
                parent=item['parent']
                prev=path/'document.json' if parent is None else path/'work'/result['steps'][parent]['worker']/'next.json'
                assert digest(prev.read_bytes())==item['input_hash']==job['files']['document.json']
                assert len(item['edit'])==int(parent is not None)
            data=read(wd/file) if (wd/file).exists() else {}
            data.pop('pid',None)
            from core import encode
            value[mode]=[job['code'],job['access_ok'],job['unchanged'],job['files'],digest(encode(data))]
        out[label]=value
    return dict(result={k:v for k,v in result.items() if k not in ('steps','invalid')},states=out)
