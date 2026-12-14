"""Plan and audit a Study 9 ledger. No CLI for live dispatch, no answer-key imports."""
from collections import Counter
from compat09 import Problem, encode, digest, disclosure8
from aids09 import TASKS, PAIR, DIMS, COMMON, NEW_PAIRS
from contract09 import OLD, BUDGET, blocks, packet, parts, assemble, decode_b
from audit08 import check_d


def plan():
    return list(blocks(tuple(NEW_PAIRS)))


def keys():
    return [b['key']+'-'+r for b in plan() for r in b['roles']]


def build(b,role,previous):
    short = role if role=='D' else role[:-1]
    g = b['group']
    task = TASKS[PAIR[g][int(role.endswith('b'))]]
    public = {k:task[k] for k in ('inputs','outputs','request')}
    args = {}
    if short in ('CR','CG','D'):
        args['dims'] = DIMS[g]
    if short=='D':
        args['common'] = COMMON[g]
    if short=='BG':
        first = previous['BR'+role[-1]]
        if first['stage']!='ok':
            return None
        try:
            decode_b(first['text'], public)
        except Problem:
            return None
        args['b_text'] = first['text']
    result = packet(short,public,b['seed'],**args)
    # Independent projection of allowed user fields. No case, title, evaluator data or R arithmetic.
    fields = (COMMON[g] if short=='D' else public['request']) + '\n이미 정의한 입력 ' + encode(
        public['inputs']).decode() + '\n최종 입체 이름 ' + ', '.join(public['outputs'])
    if short not in ('A','BR'):
        dims = decode_b(args['b_text'], public)[0] if short=='BG' else DIMS[g]
        fields += ('\n구할 중간 치수\n' if short=='CR' else '\n독립적인 추가 입력\n')
        fields += '\n'.join(k+' = '+v for k,v in dims.items())
    system,user = result['messages']
    assert user == dict(role='user',content=fields)
    assert system['role']=='system'
    if short in ('BG','CG','D'):
        assert digest(system['content'].encode())==disclosure8.SYSTEM['G2']
    assert encode(result)==encode(disclosure8.request([system,user],b['seed']))
    return result


def static_manifest():
    schedule = plan()
    assert len(schedule)==36 and len(set(keys()))==len(keys())==396
    assert Counter(r[0] for b in schedule for r in b['roles'])==BUDGET
    assert set(Counter(b['order'] for b in schedule).values())=={9}
    assert set(Counter((b['cohort'],b['side']) for b in schedule).values())=={9}
    hashes,old,systems = {},{},{}
    for b in schedule:
        for role in b['roles']:
            key = b['key']+'-'+role
            if role.startswith('BG'):
                hashes[key] = dict(dynamic=b['key']+'-BR'+role[-1],schema='definitions-only')
                continue
            body = build(b,role,{})
            hashes[key] = digest(encode(body))
            if role=='D' and b['group'] in OLD:
                old[b['group'],b['seed']] = body
            mode = role if role=='D' else role[:-1]
            sha = digest(body['messages'][0]['content'].encode())
            assert systems.setdefault(mode,sha)==sha
    assert systems['CG']==systems['D']==disclosure8.SYSTEM['G2']
    assert sum(isinstance(v,dict) for v in hashes.values())==72
    return dict(plan=schedule,packets=hashes,systems=systems,d_matches=check_d(old))


def traverse(ledger,manifest):
    """Process saved or scheduled requests. The caller supplies the guarded single writer."""
    assert manifest==static_manifest()
    original = {}
    for b in manifest['plan']:
        records = {}
        for role in b['roles']:
            key = b['key']+'-'+role
            body = build(b,role,records)
            if body is None:
                assert role.startswith('BG')
                rec = ledger.skip(key,'B definition unavailable')
            else:
                raw = encode(body)
                if not role.startswith('BG'):
                    assert digest(raw)==manifest['packets'][key]
                rec = ledger.call(key,body)
                if ledger.request(key)!=raw:
                    raise ValueError('stored request drift')
                if role=='D' and b['group'] in OLD:
                    original[b['group'],b['seed']] = raw
            records[role] = rec
        yield b,records
    assert check_d(original)==manifest['d_matches']


def documents(b,records):
    group = b['group']
    for side,case in zip('ab',PAIR[group],strict=True):
        for arm in 'ABCD':
            rel,geom = parts(records,arm,side)
            info = assemble(arm,TASKS[case],rel,geom,DIMS[group] if arm in 'CD' else None)
            yield dict(case=case,arm=arm,side=side,key=b['key']+'-'+arm+side,
                       r_key=None if arm=='A' else b['key']+'-'+('C' if arm=='D' else arm)+'R'+side,
                       g_key=b['key']+'-'+('D' if arm=='D' else arm+('' if arm=='A' else 'G')+side),
                       submitted=info)
