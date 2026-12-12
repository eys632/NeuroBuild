"""Read-only reproduction of a non-finite metric, independent of selection and scoring."""
from pathlib import Path
import sys,json,hashlib
X=Path(__file__).resolve().parents[2]/"runtime/generalization/experiment13"
root=X.parents[2]
sys.path.insert(0,str(root))
from experiments.minimal12 import physics
from backend import autonomous_agent as core, sandbox_runner as vm
read=lambda f:json.loads(f.read_bytes())
digest=lambda b:hashlib.sha256(b).hexdigest()
core.check_isolation()
case,source=sys.argv[1:]
entry=next(r for r in read(X/'frozen.json')['order'] if r['key']==case)
job=read(X/'jobs'/entry['job_id']/'result.json')
assert job['status']=='infrastructure_failed' and 'nan' in job['error']
failed_id=job['error'].split('No trusted measurement ')[1].split()[0]
bad=vm.get_job(failed_id)
original=vm.get_job(source)
old=json.loads(original['stdout'])
assert old['sha256']==job['input_sha256']==digest(vm.read_artifact(source,'candidate.ifc'))
candidate=job['attempts'][-1]
raw=vm.read_artifact(candidate['runner']['job_id'],'candidate.ifc')
assert digest(raw)==candidate['candidate_sha256']
requested=json.loads(job['calls'][-1]['public_response'])['queries']
options=dict(roots=sorted(old['roots']),old_mesh={k:v['mesh'] for k,v in old['items'].items() if 'mesh'in v},
             selected=job['selected_ids'],queries=[q for q in requested if physics._query(q)])
body=(root/'backend/quality_probes/open_delta.py').read_text('utf8').split('def pose_and_vertices(',1)[0]
body+='\noptions=json.loads('+repr(json.dumps(options,ensure_ascii=True,allow_nan=False,separators=(',',':')))+')\n'
body+=(root/'experiments/minimal12/physics_guest.py').read_text('utf8').split('print(json.dumps(output,')[0]
body+="""
import math
def bad_paths(t,path,found):
    if isinstance(t,dict):
        for k,v in t.items():bad_paths(v,path+[k],found)
    elif isinstance(t,list):
        for n,v in enumerate(t):bad_paths(v,path+[n],found)
    elif isinstance(t,float) and not math.isfinite(t):found.append(path)
found=[]
bad_paths(output,[],found)
checks=[dict(id=k,empty_projection=projection(k).is_empty,area_m2=projection(k).area,extent=rounded(meshes[k].size))
        for k in meshes if k in added]
print(json.dumps(dict(ifc=output['sha256'],non_finite=found,checks=checks),allow_nan=False))
Path('/work/candidate.ifc').write_bytes(raw)
"""
out=X/'diagnostic'/case
out.mkdir(exist_ok=False,parents=True)
(out/'diagnose.vm.py').write_text(body,'utf8')
r=vm.run_code(body,raw)
(out/'logs.json').write_text(json.dumps(dict(diagnostic=r,previous=original,failed=bad),indent=2),'utf8')
assert r['status']=='succeeded' and vm.read_artifact(r['job_id'],'candidate.ifc')==raw
evidence=json.loads(r['stdout'])
assert evidence['ifc']==digest(raw)
print(evidence,original['duration_ms'],bad['duration_ms'])
