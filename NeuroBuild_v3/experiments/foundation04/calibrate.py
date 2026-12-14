"""Before sampling. Human round-trips, five negative controls and disjoint pilot."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from bench import design
from wire import save,read
from tasks import TASKS
from reference import rows,negative
from language import parse,emit,FORMATS


def perform(dest,smoke):
    cases={}
    for k in list(TASKS)+['pilot']:
        for fmt in FORMATS:
            text=emit(fmt,rows(k))
            assert parse(fmt,text)==rows(k)
            cases['ref-'+k+'-'+fmt]=(k,fmt,text)
    for label,(k,commands) in negative().items():
        cases[label]=(k,'F1',emit('F1',commands))
    for fmt in FORMATS:
        cases['pilot-'+fmt]=('pilot',fmt,read(smoke/fmt/'response.json')['message']['content'])
    def attempt(key):
        folder=dest/key
        case,fmt,text=cases[key]
        save(folder/'control.json',dict(case=case,fmt=fmt,submission=text))
        r=design(folder,case,fmt,text)
        save(folder/'result.json',r)
        print(key,r['stage'],r['first'],r['reason'][:120],flush=True)
        return r
    with ThreadPoolExecutor(7) as pool:
        table=dict(zip(cases,pool.map(attempt,cases)))
    summary={k:{x:v[x] for x in ('stage','first','reason','initial','success')} for k,v in table.items()}
    save(dest/'summary.json',summary)
    for k in list(TASKS)+['pilot']:
        series=[table['ref-'+k+'-'+f] for f in FORMATS]
        assert all(r['success'] for r in series),k
        assert len({r['canonical'] for r in series})==1
        for step in series[0]['steps']:
            assert all(r['steps'][step]['files']==series[0]['steps'][step]['files'] for r in series), (k,step)
    for key,stage in dict(fixed='edit',swap='edit',film='initial',missing='invalid',strict='guard').items():
        assert table[key]['stage']==stage,key
    print('All calibration gates met.')


if __name__=='__main__':
    perform(*[Path(s).resolve() for s in sys.argv[1:]])
