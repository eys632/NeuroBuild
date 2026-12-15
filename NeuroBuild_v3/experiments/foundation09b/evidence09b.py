"""Offline phase 2 audit of telemetry, measurements and dimension usage. No re-grading."""
from collections import Counter
from datetime import datetime
from pathlib import Path

from phase09b import ROOT, encode, parse, read, require, sha, inputs, ledger, save, publish
from pairs09b import csv_bytes
import telemetry09
import viewdata09 as view


def load(path):
    return parse(read(path))


def resources(root):
    service = root/'service'
    main = service/'main'
    window = load(root/'window.json')
    release = load(root/'released.json')
    baseline = load(main/'baseline.json')
    pilot = load(main/'pilot-review.json')
    require(pilot['context']==baseline['ps']['context_length']==16384 and
            pilot['digest']==baseline['ps']['digest'] and baseline['gpu']['uuid']==window['device'],
            'pilot and main identities')
    require(release['pids_gone']==[baseline['runner'],baseline['serve']] and release['cad_slots_free']==2,
            'release evidence')
    phases, series = {}, []
    for phase in ('pilot','preload','collect','primary','replay'):
        if phase in ('primary','replay'):
            folder, = (p.parent for p in root.glob('monitor-*/'+phase+'-end.json'))
        else:
            folder = service if phase=='pilot' else main
        identity = baseline if phase!='pilot' else dict(gpu=baseline['gpu'],runner=pilot['runner'])
        phases[phase], rows = telemetry09.phase(folder,phase,identity)
        series.extend(rows)
    require(all(datetime.fromisoformat(a['end'])<=datetime.fromisoformat(b['start'])
                for a,b in zip(list(phases.values()),list(phases.values())[1:])), 'overlapping phases')
    obs = []
    packets = load(root.parent/'offline/budget.json')['targets']
    calls = load(root/'calls.json')
    for t,c in zip(packets,calls,strict=True):
        require(t['key']==c['key'] and c['request']==t['sha256'] and c['calls']==1,'budget or count')
        entries = load(main/(t['sha256']+'.json'))['samples']
        require(entries and all(s['runner']==baseline['runner'] and s['runner_mib']>0 and
                               s['gpu']['uuid']==window['device'] for s in entries),'GPU coverage')
        obs.extend(entries)
    start,end = window['start'], release['end']['kst']
    output = dict(start=start,end=end,scheduled_until=window['end'],
                  elapsed=(datetime.fromisoformat(end)-datetime.fromisoformat(start)).total_seconds(),
                  phases=phases,calls=len(calls),observations=len(obs),
                  gpu_util=telemetry09.stats([s['gpu']['util'] for s in obs]),
                  runner_mib=telemetry09.stats([s['runner_mib'] for s in obs]),
                  pilot=pilot,release=release)
    save(root/'resources.json',output)
    publish(root/'resources.csv',csv_bytes(series))
    return output


def verify_records(root):
    frozen, targets = inputs()
    collector, args = ledger(frozen, targets)
    calls = load(root/'calls.json')
    answers = load(root/'answers.json')
    primary, replay = [load(root/p/'summary.json') for p in ('primary','replay')]
    for summary in (primary,replay):
        stable = [{k:v for k,v in r.items() if not k.endswith('_seconds')} for r in summary['rows']]
        require(sha(encode(stable))==summary['stable'], 'score fingerprint')
    require(primary['stable']==replay['stable'] and primary['items_sha256']==replay['items_sha256'],
            'primary/replay')
    from view09b import _baseline
    proof = load(view.REF/'proof.json')['evidence']
    refs = {}
    dims, steps, comparisons = [], [], []
    with collector.Collector(*args) as data:
        for key, call, row, rep in zip(targets,calls,primary['rows'],replay['rows'],strict=True):
            require(key==call['key']==row['g_key']==rep['g_key'] and data.request(key)==encode(targets[key]['packet']),
                    'requested bytes')
            answer = answers[row['key']]
            response = data.result(key)
            require(response.pop('text')==answer['geometry'] and response==call and
                    answer['first']==targets[key]['first'], 'answers')
            a,b = [root/p/row['key'] for p in ('primary','replay')]
            info = load(a/'compiled.json')
            require(info==load(b/'compiled.json') and info['dims']==answer['dims'], 'assembly')
            case = row['case']
            diag = view._diagnostics(a,row,info)
            require(diag==view._diagnostics(b,rep,info), 'dimension diagnostics')
            for name, definition in info['dims'].items():
                effects = [s['effect'] for s in diag.get(name,[])]
                dims.append(dict(key=row['key'],case=case,success=row['success'],name=name,
                                 definition=definition,expression=parse(answer['first'])['expressions'][name],
                                 use=row['use'].get(name,'unreached'),minus=effects[0] if effects else '',
                                 plus=effects[1] if effects else '',changed='changed' in effects))
            count = equal = failures = reached = invalid = saved = preserved = 0
            if case not in refs:
                refs[case] = _baseline(view,case,{},proof)
            trees = {k:view._tree(t,view.TASKS[case]['inputs']) for k,t in info['trees'].items()}
            if info['doc'] is None:
                for s in view._steps(case,None,None,trees,{},refs[case]):
                    steps.append(dict(key=row['key'],step=s['id'],kind=s['kind'],status='unreached',
                                      reached=False,passed=False,preserved=None,inputs=encode(s['inputs']).decode(),
                                      dimensions=encode(s['dimensions']).decode(),actual='{}',
                                      targets=encode(s['expected']).decode(),measurements=0,differences='[]'))
            else:
                path1,r1 = view._checked_index(a,'design')
                path2,r2 = view._checked_index(b,'design')
                for r,score in ((r1,row),(r2,rep)):
                    require(r['stable']==score['proof'] and not r['environment'], 'grade')
                    view._verify_design(r,info)
                pairs = []
                for path,result in ((path1,r1),(path2,r2)):
                    trees = {k:view._tree(tree,view.TASKS[case]['inputs']) for k,tree in info['trees'].items()}
                    pairs.append(list(view._steps(case,path,result,trees,{},refs[case])))
                for s,t in zip(*pairs,strict=True):
                    require(s==t,'different measurements, geometry or edit outcome')
                    count += len(s['metrics'])
                    equal += sum(x==y for x,y in zip(s['metrics'],t['metrics'],strict=True))
                    failures += sum(not m['ok'] for m in s['metrics'])
                    reached += s['reached']
                    invalid += s['kind']=='invalid'
                    saved += bool(s['meshes'])
                    preserved += s['preserved'] is True
                    compact = lambda v:encode(v).decode()
                    steps.append(dict(key=row['key'],step=s['id'],kind=s['kind'],status=s['status'],
                                      reached=s['reached'],passed=s['success'],preserved=s['preserved'],
                                      inputs=compact(s['inputs']),dimensions=compact(s['dimensions']),
                                      actual=compact(s['actual']),targets=compact(s['expected']),
                                      measurements=len(s['metrics']),
                                      differences=compact([m for m in s['metrics'] if not m['ok']])))
            comparisons.append(dict(key=row['key'],stage=row['stage'],passed=row['success'],
                                    assembled=info['doc'] is not None,states_reached=reached,invalid=invalid,
                                    reopened=saved,preserved=preserved,metrics=count,equal=equal,failed=failures,
                                    primary_s=row['cad_seconds']+row['diagnostic_seconds'],
                                    replay_s=rep['cad_seconds']+rep['diagnostic_seconds']))
    for name,rows in [('dimensions',dims),('edits',steps),('reproduction',comparisons)]:
        publish(root/(name+'.csv'),csv_bytes(rows))
    summary = dict(stable=primary['stable'],n=len(comparisons),stages=dict(Counter(r['stage'] for r in comparisons)),
                   use=dict(Counter(d['use'] for d in dims)),changed=sum(d['changed'] for d in dims),
                   **{f:sum(r[f] for r in comparisons) for f in ('metrics','equal','failed','states_reached',
                      'invalid','reopened','preserved','primary_s','replay_s')})
    save(root/'reproduction.json',summary)
    return summary


if __name__=='__main__':
    print(verify_records(ROOT))
    print(resources(ROOT)['elapsed'])
