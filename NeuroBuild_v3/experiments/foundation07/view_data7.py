"""Join only each assigned attempt's CAD record and feedback. No reference replacement."""
from collect7 import *
from execute import observations
from oracle7 import ref_r

def make(root):
    meshes={}
    data=read(root/'summary.json')
    records=data['rows']
    output=[]
    docs={}
    def design(key):
        item=records[key]
        tok=item['token']
        if tok not in docs and tok:
            folder=root/'docs'/tok
            r=read(folder/'result.json')
            by_step=observations(folder,r)
            steps={}
            for s,trace in r['steps'].items():
                obs=by_step.get(s)
                m=None
                if obs and obs['mesh']['f']:
                    assert all(trace['files'][name+'.brep']==v['sha256'] for name,v in obs['objects'].items())
                    m=digest(encode(obs['mesh']))
                    meshes[m]=obs['mesh']
                steps[s]=dict(mesh=m,status=trace['status'],p=trace['p'],metrics=obs['metrics'] if obs else [],
                              reason=trace['reason'])
            docs[tok]=dict(steps=steps,bad=[dict(edit=v.get('edit',{}),verdict=v['verdict'])
                                          for v in r['invalid']])
        return dict(success=item['success'],stage=item['stage'],reason=item['reason'],
                    **docs.get(tok,dict(steps={},bad=[])))
    for a in assignments():
        k,g=a['key'],a['group']
        row=read(BATCH/'done'/(k+'.json'))
        report=read(BATCH/'probes'/k/'report.json')
        assert row['probe']==digest(encode(report))
        arms={}
        for arm,v in row['chosen'].items():
            reply=row['initial']['G'] if arm=='A' else row['replies'][row['mapping'][arm]]
            arms[arm]=dict(action=v['action'],text=v['record']['text'] or '',reply=reply['text'] or '',
                           seconds=reply['seconds'])
            for method in (['G'] if a['scope']=='synthetic' else ['RG','G']):
                arms[arm][method]=[design(f'{k}/{arm}/{method}/{case}') for case in PAIR[g]]
        descriptions=[dict(name=c,title=TASKS[c]['title'],request=TASKS[c]['request'],
               reference=ref_r(c),r=row['initial'].get(str(i+1),{}).get('text') or '')
               for i,c in enumerate(PAIR[g])]
        output.append(dict(pair=g if a['scope']!='synthetic' else k,seed=a['seed'],scope=a['scope'],
               common=COMMON[g],dims=DIMS[g],initial=row['initial']['G']['text'] or '',
               diagnosis=report['diagnosis'],feedback=report['feedback'],arms=arms,cases=descriptions))
    return dict(rows=output,meshes=meshes,summary=sha(root/'summary.json'),demo=False)

if __name__=='__main__':
    data=make(LAB/sys.argv[1])
    lock(LAB/'view.json',data)
    print(len(data['rows']),len(data['meshes']),sha(LAB/'view.json'))
