"""Post-experiment diagnostic only. Verify immutable valid bases and inspect invalid outputs.
The observation target is the last valid state, not a proposed solution to an impossible edit.
"""
from pathlib import Path
import sys

from run import inspect, initial, put, read, sha
from remeter import verify


def check(directory,out):
    verify(directory)
    base=read(directory/'main.json')
    results={}
    for key,row in read(directory/'invalid.json').items():
        kind,arm=key.split('-')
        accepted=read(directory/'rows'/('last-'+arm+'-'+kind+'.json'))
        folder=directory/'workers'/row['base']
        assert accepted['pointer']==folder.name==base['edge-'+arm]['start']['run']
        for p,value in accepted['hashes'].items():
            assert sha(folder/p)==value
        work=directory/'workers'/row['run']
        info=dict(rejected=row['rejected'],base=folder.name,intact=True)
        if not row['rejected']:
            result=read(inspect(out,work,'edge',initial('edge'))/'observation.json')
            info.update(labels=read(work/'next.json')['inputs'],actual_length=result['objects']['o']['bounds'][3],
                        actual_gaps=result['gaps'],base_geometry_retained=result['pass'])
        results[key]=info
    # The reversed C test needs pairing with the already-reversed unmodified D.
    tests=read(directory/'mutations.json')
    for c,d in ((tests['reverse-C'][0],base['mid-D']['start']),
                (base['mid-C']['start'],tests['reverse-D'][0])):
        seq=read(directory/'workers'/c['run']/'document.json')['commands']
        graph=read(directory/'workers'/d['run']/'document.json')['graph']
        assert seq==[[k,v] for k,v in graph.items()]
    verify(directory)
    return results


if __name__=='__main__':
    if not __debug__:
        raise SystemExit('Assertions required')
    out=Path(sys.argv[3]).resolve()
    out.mkdir()
    a,b=[check(Path(path).resolve(),out) for path in sys.argv[1:3]]
    for k in a:
        assert {i:x for i,x in a[k].items() if i!='base'}=={i:x for i,x in b[k].items() if i!='base'}
    put(out/'postcheck.json',dict(primary=a,replay=b))
    put(out/'manifest.json',{p.relative_to(out).as_posix():sha(p)
        for p in sorted(out.rglob('*')) if p.is_file() and 'private' not in p.parts})
    print([x for x in a.values() if not x['rejected']])
