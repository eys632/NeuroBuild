"""Measure sealed BREP bytes again. Never rewrite trial results or generate geometry."""
from concurrent.futures import ThreadPoolExecutor
import datetime
from pathlib import Path
import sys
import run

BATCHES = ('main','mutations','splice')


def verify(source):
    hashes=run.read(source/'manifest.json')
    for name,h in hashes.items():
        p=(source/name).resolve()
        if not p.is_relative_to(source) or run.sha(p)!=h:
            raise ValueError(name)
    return len(hashes)


def entries(source):
    for batch in BATCHES:
        for key,rows in run.read(source/(batch+'.json')).items():
            pairs=rows.items() if isinstance(rows,dict) else enumerate(rows)
            for step,r in pairs:
                yield f'{batch}/{key}/{step}', r


def repeat(source,out,item):
    key,row=item
    folder=source/'workers'/row['run']
    if {k:run.sha(p) for k,p in run.shapes(folder).items()}!=row['solids']:
        raise ValueError(key)
    new=run.inspect(out,folder,row['case'],row['p'])
    observed=run.read(new/'observation.json')
    old=row.get('geometry')
    equal=None
    if row.get('read'):
        prior=run.read(source/'workers'/row['read']/'observation.json')
        equal=all(observed[k]==v for k,v in prior.items() if k!='pid')
    assert {k:m['sha256'] for k,m in observed['objects'].items()}==row['solids']
    return key,dict(read=new.name,original=old,current=observed['pass'],identical=equal)


def main(source):
    out=run.LAB/('remeter-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    out.mkdir()
    print(out,flush=True)
    n=verify(source)
    run.put(out/'source.json',dict(source=source.name,manifest=run.sha(source/'manifest.json'),
                                    checked=n,observer=run.sha(run.HERE/'observe.py')))
    with ThreadPoolExecutor(6) as pool:
        items=[item for item in entries(source) if 'solids' in item[1]]
        result=dict(pool.map(lambda t:repeat(source,out,t),items))
    run.put(out/'recheck.json',result)
    verify(source)
    run.put(out/'manifest.json',{p.relative_to(out).as_posix():run.sha(p)
            for p in sorted(out.rglob('*')) if p.is_file() and 'private' not in p.parts})
    print(len(result),'measured',sum(r['original'] is None for r in result.values()),'previously missing',
          sum(r['identical']==False for r in result.values()),'different observations')


if __name__=='__main__':
    main(Path(sys.argv[1]).resolve())
