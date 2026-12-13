"""Experiment-only state. Never touch the shared operations isolation marker."""
import json
from experiments.minimal16 import protocol as inherited
from pathlib import Path
from backend import autonomous_agent as core, sandbox_runner as vm
from backend.code_agent import preflight,utc,LocalModel
from experiments.minimal14.protocol import digest,read,write,fingerprint
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
LAB=ROOT/'runtime/generalization/experiment17'
OLD=LAB.parent/'experiment16'
MODEL='qwen3-coder:30b'
core.DATA=LAB

def identity():
    prior=read(OLD/'frozen.json')
    m=LocalModel(MODEL)
    assert m.identity['digest']==prior['arms']['V']['digest']
    assert m.identity['ollama_version']==prior['ollama']
    assert m.identity['quantization']==prior['arms']['V']['quantization']
    assert prior['settings']['budget']==core.LIMITS and prior['settings']['options']==core.OPTIONS
    assert prior['settings']['library']==core.bim_knowledge.LIBRARY_HASH
    return m

def ready(fresh=False):
    prior=read(OLD/'after.json')['vm']
    current=preflight() if fresh else core.check_isolation()
    assert all(prior[k]==current[k] for k in prior if k!='checked_at')
    return current
