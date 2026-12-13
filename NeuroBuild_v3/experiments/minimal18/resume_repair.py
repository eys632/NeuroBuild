"""Restore the missing display-only baseline index without resubmitting any model or design.
This adapter is for a sealed B run. It changes neither prompt, code, budget nor scoring.
"""
import json
from unittest.mock import patch
from . import repair as r
from .protocol import LAB,vm,ready,read,write,digest,core,utc


class Indexed(r.LabJob):
    def screen(self,source):
        p,raw=r.bound(self.result['paired_replay'])
        assert self.case['input_ifc']==raw
        self.result['survey']=dict(objects=p['payload']['world_bounds'])
        return super().screen(source)


def finish_interrupted(row):
    p,raw=r.bound(row)
    folder=r.WORK/'jobs'/row['job_id']
    path=folder/'result.json'
    marker=r.WORK/'done'/(row['job_id']+'.json')
    if marker.exists() or not path.exists():return
    initial=read(path)
    assert initial['status']=='running' and len(initial['calls'])==len(initial['attempts'])==1
    rec=initial['attempts'][0]
    r.check_call(folder,row,p)
    origin=LAB/'interruptions'/row['job_id']
    r.store(origin/'result.json',path.read_bytes())
    r.store(origin/'trace.log',(LAB/'repair-run.log').read_bytes())
    assert initial['paired_replay']==row and rec['runner']['verification']['status']=='passed'
    assert digest(raw)==initial['input_sha256']
    assert digest(core.public_code(initial['calls'][0]['public_response']).encode())==rec['code_sha256']
    ready()
    jid=rec['runner']['job_id']
    out=vm.read_artifact(jid,'candidate.ifc')
    assert digest(out)==rec['candidate_sha256'] and vm.read_artifact(rec['result_probe'],'candidate.ifc')==out
    probe=vm.get_job(rec['result_probe'])
    assert probe['status']=='succeeded' and probe['verification']['status']=='passed'
    view=r.WORK/'views'/row['job_id']
    for file in ('scene.json','candidate.ifc'):r.store(view/file,vm.read_artifact(jid,file))
    initial['survey']=dict(objects=p['payload']['world_bounds'])
    prior=r.minimal.index(initial['survey'])
    current=json.loads(probe['stdout'])
    assert len(current['objects'])==current['total']
    after=r.minimal.index(current)
    rec['observed']=dict(changed=[v for k,v in after.items() if v!=prior.get(k)],
        absent=sorted(set(prior)-set(after)),bytes_changed=out!=raw,
        note='Recovered display delta using sealed original survey and already completed result probe.')
    rec.update(input_sha256=initial['input_sha256'],static_job_id=initial['static'][0]['job_id'])
    initial.update(status='candidate_only',recovery=dict(initial=r.sha(origin/'result.json'),at=utc(),
        reason='missing baseline survey for display delta',additional_model_calls=0,additional_vm_jobs=0))
    core.save(path,initial)
    write(marker,r.hashes(r.WORK,[*folder.glob('*'),*view.glob('*')]))


def run():
    plan=r.frozen()
    print('sealed display index adapter',r.sha(r.HERE/'resume_repair.py'),flush=True)
    for row in plan['order']:finish_interrupted(row)
    with patch.object(r,'LabJob',Indexed):r.run()


if __name__=='__main__':run()
