"""Test-only gold operations for layer 1. Never imported from the design workflow."""
from .protocol import LAB,read,write,fingerprint,digest,utc
from . import observations as o,intent as i,verifier as v

OPS={
    'P1':['name','move'],'P2':['name'],'P3':['move'],'P4':['move'],
    'P5':[None,'create'],'P6':['create'],'P7':['create'],'P8':['cut'],
    'P9':['create','create'],'P10':['move']}
# Predeclared roots of the single controlled discrepancy. Generic rejection is not sufficient.
CAUSES={
 'P1':['missing required move','displacement','bbox delta Y'],
 'P2':['outside scope move','unauthorized move','forbidden move'],
 'P3':['displacement','bbox delta X'],
 'P4':['outside scope move','missing required move','displacement','bbox delta X'],
 'P5':['height '],'P6':['connected ','orthogonal_turn '],'P7':['gap '],
 'P8':['through '],'P9':['assignment has no complete match','center '],
 'P10':['outside scope rotation','unauthorized rotation','forbidden rotation']}
def contract(s):
    q=s['request'];key=s['key'];sel=s['selected_ids']
    clauses=i.parts(q)
    # Inputs and original survey only. Test contract is fixed before opening either variant.
    f=dict(request=q,base=s['sha256'],selection=sel,version=1)
    cat=o.catalog(s)
    base=read(o.PAIR/s['scene'])
    fields={}
    for k in sel:
        fields[k]=dict(name=None)
    actions=[]
    for index,op in enumerate(OPS[key]):
        if not op:continue
        c='Q'+str(index);p=clauses[c]
        actions.append(dict(clause=c,op=op,id='fresh' if op=='create' else sel[0],
                     quote=p['text'],span=p['span'],mode='required',basis='explicit test only'))
    traits=[dict(clause='Q0',kind='orthogonal_turn')] if key=='P6' else []
    return i.seal(i.assemble_record(f,fields,cat,clauses,actions,[],traits))

def run():
    root=LAB/'rules'
    from .compare import check
    check()
    jobs=read(o.PAIR/'inputs.json')['jobs']
    scopes={s['key']:contract(s) for s in jobs}
    write(root/'contracts.json',scopes)
    results={}
    for s in jobs:
        k=s['key']
        results[k]=[v.assess(scopes[k],o.record(s,x))[-1] for x in s['variants']]
    write(root/'decisions.json',results)
    truth=read(o.PAIR/'truth.json')
    for k,r in results.items():
        a,b=[r[truth[k][e]] for e in ('positive','negative')]
        why=any(x in y for x in CAUSES[k] for y in b['violations'])
        print(k,a['passed'],b['passed'],why,flush=True)
        assert a['passed'] and not b['passed'] and why
    write(root/'sealed.json',{p.name:digest(p.read_bytes()) for p in (root/'contracts.json',root/'decisions.json')})
if __name__=='__main__':run()
