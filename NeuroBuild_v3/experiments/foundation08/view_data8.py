"""Read-only join of the sealed public answers and the meshes from the same CAD state."""
from base8 import LAB, PRIOR, BATCH, read, lang, sha, digest, encode, lock
import sys
import pairs8 as p


def make(root):
    summary = root / 'summary.json'
    src = read(summary)
    assert sha(summary) == read(root / 'time.json')['summary']
    retro = root.name.startswith('retro')
    batch = PRIOR/'batch' if retro else BATCH
    assert src['source'] == sha(batch/'records.json')
    hashes = read(batch/'records.json')
    docs, meshes, calls, rows = {}, {}, {}, []
    methods = [r+g for r in (['R0','R*'] if retro else ['R0','R1','R*']) for g in ('G0','G1','G2','G*')]

    def collect(folder, result):
        states = {}
        for name, trace in [*result['steps'].items(),
                            *((f'bad{i}',v) for i,v in enumerate(result['invalid']))]:
            state = {k:trace[k] for k in ('p','status','reason','verdict','flags','preserved','correct','flips')
                     if k in trace}
            if 'observer' in trace:
                obs = read(folder/'work'/trace['observer']/'observation.json')
                assert all(trace['files'][k+'.brep'] == obj['sha256'] for k,obj in obs['objects'].items())
                assert obs['pass'] == trace['ok'] and obs['pass'] == all(m['ok'] for m in obs['metrics'])
                state.update(metrics=obs['metrics'], objects=obs['objects'])
                if obs['mesh']['f']:
                    state['mesh'] = digest(encode(obs['mesh']))
                    meshes[state['mesh']] = obs['mesh']
            states[name] = state
        return states

    def design(key, arm, case):
        item = src['rows'][f'{key}/{arm}/{case}']
        tok = item['token']
        assert item['case'] == case and item['arm'] == arm and item['key'] == key
        if tok and tok not in docs:
            folder = root/'docs'/tok
            result = read(folder/'result.json')
            assert result['success'] == item['success'] and result['stage'] == item['stage']
            text = read(folder/'submission.json')
            assert read(folder/'document.json')['commands'] == lang.parse('F2', text)
            docs[tok] = dict(steps=collect(folder,result), f2=text)
        return item

    for key in sorted({r['key'] for r in src['rows'].values()}):
        done = batch/'done'/(key+'.json')
        assert sha(done) == hashes[key]
        index = read(done)
        group, seed = key.rsplit('-',1)
        arms = {k:[design(key,k,c) for c in p.PAIR[group]] for k in methods}
        info = arms[methods[0]][0]
        rows.append(dict(key=key, pair=group, seed=int(seed), scope=info['scope'], common=p.COMMON[group],
                         dims=p.DIMS[group], arms=arms,
                         cases=[dict(name=c, title=p.TASKS[c]['title'], request=p.TASKS[c]['request'])
                                for c in p.PAIR[group]]))
        for pair in arms.values():
            for item in pair:
                for ref, part in [('rid','relations'), ('gid','geometry')]:
                    id_ = item[ref]
                    if id_ in calls:
                        continue
                    parent, role = id_.split('/')
                    assert parent == key
                    model = '*' not in role
                    plan = src[part][id_]
                    if model:
                        orig = {'R0a':'1','R0b':'2'}.get(role,'G') if retro else role
                        record = read(batch/'calls'/key/orig/'record.json')
                        if retro:
                            assert record == index['initial'][orig]
                        else:
                            assert digest(encode(record)) == index[orig]
                        assert digest((record['text'] or '').encode()) == plan['body']
                        calls[id_] = {k:record[k] for k in ('text','output','prompt','seconds','done_reason')}
                    else:
                        calls[id_] = dict(text=None)
    assert len(rows) == (18 if retro else 54)
    assert len(src['rows']) == 2*len(rows)*len(methods)
    assert set(calls) == set(src['relations']) | set(src['geometry'])
    assert set(docs) == set(src['checks'])
    return dict(rows=rows, retro=retro, methods=methods, calls=calls, meshes=meshes, docs=docs,
                relations=src['relations'], geometry=src['geometry'], sensors=src['sensors'],
                summary=sha(summary), records=src['source'])


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Enable assertions')
    target = LAB / sys.argv[1]
    assert target.resolve().parent == LAB.resolve()
    data = make(target)
    dest = LAB/'ui-test' if data['retro'] else LAB
    lock(dest/'view.json', data)
    print(len(data['rows']), len(data['meshes']), sha(dest/'view.json'))
