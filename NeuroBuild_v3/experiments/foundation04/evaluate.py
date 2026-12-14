"""Offline scoring and repeat scoring, no model client calls or substitutions."""
import argparse
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from collections import Counter

from wire import HERE, LAB, read, save, encode, digest
from bench import design
from reading import score
from language import FORMATS
from tasks import OLD


def sha(path):
    return digest(path.read_bytes())


def requests(batch):
    frozen=read(batch/'frozen.json')
    assert sha(batch/'schedule.json')==frozen['schedule_sha256']
    assert sha(batch/'exposure.json')==frozen['exposure_sha256']
    for name,h in frozen['sources'].items():
        assert sha(HERE/name)==h, name
    plan=read(batch/'schedule.json')
    assert list(plan)==list(frozen['requests']) and len(plan)==180
    data={}
    for key,info in plan.items():
        h=frozen['requests'][key]
        assert sha(batch/'requests'/(key+'.json'))==h
        attempts=sorted((batch/'calls'/key).glob('*/meta.json'))
        if not attempts:
            raise ValueError('incomplete acquisition: '+key)
        assert len(attempts)<=2
        for f in attempts:
            meta=read(f)
            assert meta['request']==sha(f.parent/'request.json')==h
            assert meta['model_digest']==frozen['digest']
            if meta['ok']:
                assert f==attempts[-1] and sha(f.parent/'response.json')==meta['response']
                content=read(f.parent/'response.json')['message']['content']
                assert digest(content.encode())==meta['content_sha']
        data[key]=dict(**info,attempts=len(attempts),meta=meta,content=content if meta['ok'] else None)
    return data


def observation(root,item):
    return read(root/'work'/item['observer']/'observation.json')


def fingerprint(folder,r):
    """Exclude volatile pid, elapsed time and random directory names, not measurement results."""
    snap={}
    for key,item in (list(r.get('steps',{}).items())+
                     [('bad'+str(i),x) for i,x in enumerate(r.get('invalid',[]))]):
        record={k:v for k,v in item.items() if k not in ('worker','observer')}
        for name,log in [('worker','engine-log.json'),('observer','observation.json')]:
            if name not in item:
                continue
            wd=folder/'work'/item[name]
            job=read(wd/'job.json')
            record[name]=[job[k] for k in ('code','access_ok','files','unchanged')]
            if (wd/log).exists():
                props=read(wd/log)
                props.pop('pid')
                record[name].append(digest(encode(props)))
        snap[key]=digest(encode(record))
    return dict(decision={k:v for k,v in r.items() if k not in ('steps','invalid')},states=snap)


def counts(data,rows):
    result={}
    for kind in ['main','old','new','read','copy']:
        result[kind]={}
        for fmt in FORMATS:
            chosen=[rows[key]['decision'] for key,d in data.items()
                    if d['fmt']==fmt and (d['kind']==kind or
                    d['kind']=='main' and kind==('old' if d['case'] in OLD else 'new'))]
            fields=('syntax','relation','numeric','success') if kind=='read' else (
                'syntax','types','cad','initial','valid','success')
            result[kind][fmt]=dict(n=len(chosen),**{k:sum(bool(r.get(k)) for r in chosen) for k in fields},
                                   stage=dict(Counter(r['stage'] for r in chosen)))
    return result


def run(batch,dest,threads):
    started=time.perf_counter()
    data=requests(batch)
    assert dest.is_relative_to(LAB) and dest!=LAB and 1<=threads<=12
    dest.mkdir(parents=True,exist_ok=False)
    def one(key,reorder=False):
        d=data[key]
        folder=(dest/'sorted' if reorder else dest/'rows')/key
        if not d['meta']['ok']:
            r=dict(stage='transport',success=False,reason=d['meta']['error'])
        elif d['kind']=='read':
            r=score(d['case'],d['content'])
            r.update(success=all(r.values()))
            r.update(stage='pass' if r['success'] else 'syntax' if not r['syntax'] else 'answer')
        else:
            r=design(folder,d['case'],d['fmt'],d['content'],reorder=reorder)
        save(folder/'result.json',r)
        return fingerprint(folder,r)
    with ThreadPoolExecutor(threads) as pool:
        futures={k:pool.submit(one,k) for k in data}
        rows={}
        for i,(k,future) in enumerate(futures.items(),1):
            rows[k]=future.result()
            if i%15==0:
                print('collected',i,'of',len(data),round(time.perf_counter()-started,1),'s',flush=True)
        overview=counts(data,rows)
        save(dest/'primary.json',dict(rows=rows,counts=overview))
        sortable=[key for key,r in rows.items() if r['decision']['stage']=='order']
        extra={k:pool.submit(one,k,True) for k in sortable}
        diagnostic={k:f.result() for k,f in extra.items()}
        save(dest/'diagnostic.json',diagnostic)
    save(dest/'run.json',dict(seconds=time.perf_counter()-started,workers=threads,
                              batch=sha(batch/'frozen.json'),primary=sha(dest/'primary.json'),
                              diagnostic=sha(dest/'diagnostic.json'),script=sha(Path(__file__))))
    print('main',overview['main'],'sorted',len(diagnostic),flush=True)


def compare(left,right):
    a,b=read(left/'run.json'),read(right/'run.json')
    assert a['batch']==b['batch'] and left!=right
    for group in ('primary','diagnostic'):
        assert a[group]==sha(left/(group+'.json')) and b[group]==sha(right/(group+'.json'))
        x,y=(read(f/(group+'.json')) for f in (left,right))
        if group=='primary':
            print('counts',x['counts']==y['counts'])
            x,y=x['rows'],y['rows']
        assert x.keys()==y.keys()
        different=[k for k in x if x[k]!=y[k]]
        print(group,len(x),'states',sum(len(v['states']) for v in x.values()),
              'different',different,'sha256',a[group],b[group],flush=True)
        if a[group]!=b[group]:
            raise ValueError('compare decision, state hashes, native files and process evidence')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=('run','compare'))
    parser.add_argument('left',type=Path)
    parser.add_argument('right',type=Path)
    parser.add_argument('--threads',type=int,default=8)
    args=parser.parse_args()
    a,b=args.left.resolve(),args.right.resolve()
    if args.action=='run':
        run(a,b,args.threads)
    else:
        compare(a,b)
