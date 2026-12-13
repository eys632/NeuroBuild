"""Run the numerical part of the frozen policy *inside* the existing sandbox.
Payloads are JSON data. The only executable source in this bridge is repository code.
Single process, one job at a time. No production patch or guest installation.
"""
from contextlib import contextmanager, ExitStack
from unittest.mock import patch
from copy import deepcopy
from functools import lru_cache
import ast,base64,inspect,json,zlib
from .protocol import core,vm,ready,digest,HERE,fingerprint
from experiments.minimal12 import physics, agent as a12
from experiments.minimal13 import evidence
from experiments.minimal14 import agent as a14,proof
from experiments.minimal15 import binding,units
from experiments.minimal16 import verifier as v16,intent as i16,invariants
from experiments.minimal17 import verifier as v17,intent as i17

def functions(mod,names=None):
    source=inspect.getsource(mod)
    lines=source.splitlines(True)
    return '\n'.join(''.join(lines[f.lineno-1:f.end_lineno]) for f in ast.parse(source).body
        if isinstance(f,ast.FunctionDef) and (not names or f.name in names.split()))

COMMON="""import hashlib,re,itertools,math,json,base64,zlib
from math import dist,isclose
from types import SimpleNamespace as NS
from pathlib import Path
from copy import deepcopy
from hashlib import sha256
""" + inspect.getsource(core.compact)+"""
def fingerprint(obj):return sha256(compact(obj).encode()).hexdigest()
"""
LEDGER=COMMON+functions(evidence)
# Names are bound before the next module defines a function with the same name.
POLICY=(LEDGER+'\nevidence=previous=NS(inspect=inspect,round_facts=round_facts,movement=movement)\n'
    +functions(proof,'clauses make')+'\nproof=NS(make=make)\nFRAME='+repr(a14.FRAME)+'\n'
    +functions(a14,'local_axis linked_input')+'\n'+functions(i16,'match valid')
    +'\nlanguage=intent=NS(match=match,valid=valid,SIGNS='+repr(i16.SIGNS)+')\n'
    +f'KIND={units.KIND!r}\nTOL={units.TOL!r}\nEPS=TOL["m"]\n'+functions(units,'eq')+'\n'
    +functions(binding,'movement axes linked changed_fields measurement describe').replace('movement(', 'bound_movement(').replace('evidence.bound_movement(', 'evidence.movement(')+
    '\ntyped=NS(movement=bound_movement,axes=axes,linked=linked,changed_fields=changed_fields,measurement=measurement,describe=describe)\n'
    +functions(v16,'predicate')+'\nbasic=predicate\n'
    + functions(v17,'change_set rights predicate compare correspond decide reinforce').replace(
    'from experiments.minimal16.verifier import predicate as basic','').replace(
    'from experiments.minimal16 import intent as language','')+'\n')
COMPARE=COMMON+functions(physics,'_round _proposal _compare')
ADVISORY=COMMON+functions(a12,'check_assertions')
END="""
raw=Path('/job/input.ifc').read_bytes()
assert sha256(raw).hexdigest()==expected
Path('/work/candidate.ifc').write_bytes(raw)
print(base64.b64encode(zlib.compress(compact(answer).encode(),9)).decode())
"""
def packed(raw):
    return base64.b64encode(zlib.compress(raw,9)).decode()

def rpc(script,args,primary,events,tag):
    uid,h=primary['job_id'],primary['sha256']
    raw=vm.read_artifact(uid,'candidate.ifc')
    assert h==digest(raw)
    code=("import base64,zlib,json\nexpected="+repr(h)+"\nargs=json.loads(zlib.decompress(base64.b64decode('"+
          packed(core.compact(args).encode())+"')))\nexec(zlib.decompress(base64.b64decode('"+
          packed((script+END).encode())+"')))\n")
    ready()
    result=vm.run_code(code,raw)
    jid=result['job_id']
    events.append(dict(kind=tag,job=jid,sha256=digest(code.encode()),source=h,duration_ms=result['duration_ms'],
                       status=result['status'],verification=result['verification']['status']))
    if (result['status']!='succeeded' or result['verification']['status']!='passed' or
        result['resource_violation'] or vm.read_artifact(jid,'candidate.ifc')!=raw):
        raise RuntimeError('guest verification '+jid+' '+str(result.get('stderr') or result.get('error'))[-900:])
    return json.loads(zlib.decompress(base64.b64decode(result['stdout'].strip(),validate=True)))

def thin(rec):
    r={k:rec[k] for k in ('attempt','input_sha256','candidate_sha256','code_sha256','measurement','model_hypotheses') if k in rec}
    run=rec.get('runner',{})
    r.update(runner=dict(verification=dict(status=run.get('verification',{}).get('status')),
                         resource_violation=run.get('resource_violation')))
    return r

class Verification:
    def __init__(self,classic,events):
        self.classic=classic
        self.events=events
        self.cache={}

    def rpc(self,tag,program,args,primary):
        key=fingerprint([tag,args])
        if key not in self.cache:
            self.cache[key]=rpc(program,args,primary,self.events,tag)
        return deepcopy(self.cache[key])

    def compare(self,before,after,issues):
        return self.rpc('delta',COMPARE+'\nanswer=_compare(*args)',[before,after,issues],after)

    def advisory(self,request,selected,assertions,m):
        checks={k:[] for k in ('contradictions','unknown')}
        checks['details']=m['details']
        extra=self.rpc('advisory',ADVISORY+'\ncheck_assertions(*args)\nanswer={k:args[-1][k] for k in ("unknown","contradictions")}',
                       [request,selected,assertions,checks],m['details']['candidate'])
        for k,rows in extra.items():m[k].extend(rows)

    def inspect(self,request,selected,record):
        rec=thin(record)
        if not rec.get('measurement'):
            return ORIGINAL(request,selected,rec)  # missing probe, returns before numeric work
        return self.rpc('ledger',LEDGER+'\nanswer=inspect(*args)',[request,selected,rec],rec['measurement']['details']['candidate'])

    def assess(self,scope,record):
        rec=thin(record)
        m=rec['measurement']
        invariants.validate(m,source=scope['base'],candidate=rec['candidate_sha256'],selected=scope['selection'])
        receipt=v17.receipt(scope,record)
        if record.get('evidence_binding',receipt)!=receipt:raise ValueError('stale receipt')
        if self.classic:compiler=i17
        else:from . import intent as compiler
        if not compiler.valid(scope,scope['request'],scope['selection'],scope['base']):raise ValueError('authority mismatch')
        program=POLICY
        if not self.classic:program+=(HERE/'online_guest.py').read_text('utf8')
        program+="""
scope,rec=args
frames={k:{'T':v} for k,v in scope['frames'].items() if v}
e,data=linked_input(scope['request'],scope['selection'],rec,frames)
answer=[e,data,decide(scope,e,data,rec['measurement'])]
"""
        return self.rpc('frozen' if self.classic else 'joint',program,[scope,rec],m['details']['candidate'])

ORIGINAL=evidence.inspect

@contextmanager
def isolated(classic,events):
    engine=Verification(classic,events)
    with ExitStack() as stack:
        for mod,key,fn in [(physics,'_compare',engine.compare),(a12,'check_assertions',engine.advisory),
                (evidence,'inspect',engine.inspect),(v17,'assess',engine.assess)]:
            stack.enter_context(patch.object(mod,key,fn))
        yield engine
