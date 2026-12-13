"""Single-step counterfactuals on sealed review results. No calls, writes only a separate sensitivity table."""
from collections import Counter
from .protocol import LAB,OLD,read,write
from .blind_score import audit,results
from .blind import samples
from .proof import resolve

def main():
    _,trials=audit()
    data=samples()
    labels={t['view']:t for t in read(OLD/'summary/ABCDE-75/attempts.json') if t['view']}
    records=[]
    for i,o,r,views in trials:
        if not o['linked']:continue
        packet,e,m,_=data[o['sample']]
        before=r['system']
        label=labels[views[0]]
        item=r.get('parsed')
        after=resolve(e,packet,m,dict(item,role='none')) if item and not packet['selection'] else before
        records.append(dict(model=o['model'],n=i,views=views,selection=bool(packet['selection']),
            prior=before['effective'],changed=after['effective'],case=label['case'],met=label['outcome']=='met',
            proxy_miss=bool(label['unmet']['request_proxies'] or label['unmet']['common'])))
    summary={}
    for model in sorted(set(r['model'] for r in records)):
        rs=[r for r in records if r['model']==model]
        assert len(rs)==93
        summary[model]={k:results(rs,k) for k in ('prior','changed')}
        print(model,[(v['met_finish']['n'],v['miss_finish']['n']) for v in summary[model].values()])
    write(LAB/'blind/no_selection_counterfactual.json',dict(summary=summary,records=records))
if __name__=='__main__':main()
