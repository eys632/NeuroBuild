"""Reopen all archived bytes in fresh isolated guests. Never read post-hoc labels here."""
import json
from pathlib import Path
from hashlib import sha256
from experiments.minimal12 import physics
from backend import autonomous_agent as core

LAB=Path(__file__).resolve().parents[2]/"runtime/generalization/experiment13"
OLD=LAB.parent/"experiment12"
def read(path):return json.loads(path.read_bytes())
def write(path,doc):
    path.parent.mkdir(exist_ok=True,parents=True)
    with path.open('x',encoding='utf8',newline='\n') as out:
        json.dump(doc,out,ensure_ascii=False,indent=2,allow_nan=False)

def originals():
    inputs=read(LAB/"inputs.json")
    for arm in "ABCD":
        for i,uid in read(OLD/arm/"run.json")["cases"].items():
            path=OLD/arm/"jobs"/uid
            job=read(path/"result.json")
            case=inputs["jobs"][int(i)-1]
            assert all(job[k]==v for k,v in case.items())
            assert job["input_sha256"]==inputs["sha256"] and job['revision']==inputs['revision']
            yield arm,i,path,job

if __name__=="__main__":
    raw=(LAB/"base.ifc").read_bytes()
    assert sha256(raw).hexdigest()==read(LAB/'inputs.json')['sha256']
    count=0
    for arm,i,path,job in originals():
        for rec in job["attempts"]:
            if "candidate_sha256" not in rec:continue
            tag=f"{arm}-{i}-{rec['attempt']}"
            folder=OLD/'views'/tag
            cand=(folder/'candidate.ifc').read_bytes()
            assert sha256(cand).hexdigest()==rec['candidate_sha256']
            assert rec["runner"]["verification"]["status"]=="passed"
            out=LAB/'remeasured'/(tag+'.json')
            if not out.exists():
                new=physics.measure(raw,cand,job["selected_ids"],rec.get("requested_measurements",[]))
                assert new["candidate_sha256"]==rec["candidate_sha256"]
                write(out,new)
            new=read(out)
            assert new["input_sha256"]==job['input_sha256'] and new["candidate_sha256"]==rec['candidate_sha256']
            if "measurement" in rec:
                old=rec['measurement']['details']['candidate']
                print(tag,'items',old['items']==new['details']['candidate']['items'],'questions',old['queries']==new['details']['candidate']['queries'])
            else:print(tag,"reconstructed")
            count+=1
    assert count==27
