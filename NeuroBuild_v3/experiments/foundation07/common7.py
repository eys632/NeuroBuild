"""Pinned data-only runner and new workspace, no service configuration changes."""
from pathlib import Path
import sys
import time
import subprocess
import uuid

HOME=Path(__file__).resolve().parent
BASE=HOME.parents[1]
LAB=BASE/'runtime/foundations/07'
SIX=HOME.parent/'foundation06'
OLD=LAB.parent/'06'
sys.path.insert(0,str(SIX))
from interface import F4, F5, lang, Problem, encode, read, save, sha, digest, messages, geometry, compose, relation
import transport as tr
import process, bench
import importlib.util

MODEL=tr.MODEL27
SEEDS=[101,202,303]
tr.LAB=process.LAB=LAB

def lock(path,value):
    if not path.exists():
        save(path,value)
    assert path.read_bytes()==encode(value),path
    return value

def engine(root, edits=None):
    """Only expose the generic BREP primitives to the separate probe reader."""
    assert root.resolve().is_relative_to(LAB.resolve())
    spec=importlib.util.spec_from_file_location('private_bench',F4/'bench.py')
    e=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(e)
    work=e.job
    prefix=(F4/'observe.py').read_bytes()
    if edits is None:
        src=prefix.split(b'def slabs(')[0]+(HOME/'sensor.py').read_bytes()
    else:
        src=prefix.split(b'if __name__ == "__main__":')[0]+(HOME/'scorer.py').read_bytes()
        e.TASKS=edits.TASKS
        e.sequence,e.allowed,e.boundaries=edits.sequence,edits.allowed,edits.boundaries
        import execute, targets
        execute.LAB=LAB
        # Retain all original 4/5/6 readers and decisions for original cases.
        previous=execute.engine_at(root,edits.TASKS,targets)
        work=previous.job
    srcfile=root/'reader7.py'
    root.mkdir(parents=True,exist_ok=True)
    with srcfile.open('xb') as out:
        out.write(src)
    def job(folder,script,inputs):
        if script!='observe.py' or (edits and inputs['expected.json']['case'] not in edits.NEW):
            return work(folder,script,inputs)
        key=uuid.uuid4().hex[:16]
        path=folder/'work'/key
        path.mkdir(parents=True)
        assert srcfile.read_bytes()==src
        (path/script).write_bytes(src)
        for k,value in inputs.items():
            (path/k).write_bytes(value if type(value) is bytes else encode(value))
        info=process._launch(path,script,25,{script:srcfile})
        save(path/'job.json',info)
        return key,'' if info['code']==0 and info['access_ok'] else info.get('error','reader failed')
    e.job=job
    return e

def call(path,body,live):
    assert body['model']==MODEL and body['think'] is False
    # Byte tokens upper bound plus chat framing, and a check against actual server counts.
    assert sum(len(m['content'].encode()) for m in body['messages'])+256+2048<16384
    item=tr.call(path,body,offline=not live)
    assert item['prompt']+item['output']<=16384
    if not live:
        assert (path/'record.json').exists()
    lock(path/'record.json',item)
    return item
