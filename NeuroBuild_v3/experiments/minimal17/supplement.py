"""Post-seal VM confirmation, isolated from scoring, no scene reader or inference."""
from .protocol import LAB,OLD,ROOT,HERE,read,write,ready,digest
from .observations import PAIR,record
from experiments.minimal16 import invariants,measure
def check():
    assert __debug__ and (LAB/'sealed.json').is_file()
    output=LAB/'supplement'
    lock=digest((LAB/'sealed.json').read_bytes())
    refs={k['key']:k for k in read(OLD/'pairs/inputs.json')['jobs']}
    records=[]
    for spec in read(PAIR/'inputs.json')['jobs']:
        key=spec['key']
        if key not in ('P5','P8'):continue
        ref=refs[key]
        raw=(PAIR/spec['filename']).read_bytes()
        assert digest(raw)==ref['sha256']==spec['sha256']
        for i,v in enumerate(spec['variants']):
            path=output/(key+'-'+str(i)+'.json')
            data=(PAIR/v['filename']).read_bytes()
            assert digest(data)==v['sha256']==ref['variants'][i]['sha256']
            prior=record(spec,v)['measurement']
            if not path.exists():
                ready(True)
                write(path,measure.measure(raw,data,spec['selected_ids'],[]))
            new=read(path)
            assert not set(new['job_ids'])&set(prior['job_ids'])
            invariants.validate(new,source=spec['sha256'],candidate=v['sha256'],selected=spec['selected_ids'],live=True)
            for side in ('original','candidate'):
                for attr in ('items','roots','supplement','program_sha256'):
                    assert prior['details'][side][attr]==new['details'][side][attr]
            assert new['extra']==prior['extra']
            records.append(dict(key=key,index=i,jobs=new['job_ids'],prior=prior['job_ids'],matches=True,
                sha256=v['sha256'],cuts=new['extra']['cuts'],inventory=new['details']['delta']['changes'],
                contacts=new['extra']['contacts'],probe_sha256=digest(path.read_bytes())))
    assert len(records)==4 and digest((LAB/'sealed.json').read_bytes())==lock
    result=dict(scored=False,source=digest((HERE/'supplement.py').read_bytes()),sealed=lock,rows=records)
    p=output/'recheck.json'
    if p.exists():assert read(p)==result
    else:write(p,result)
    print('Additional guest-only verification, pairs',len(records),'VM jobs',sum(len(x['jobs'])for x in records))
if __name__=='__main__':check()
