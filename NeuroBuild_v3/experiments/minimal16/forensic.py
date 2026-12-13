"""Study 15 read-only reconstruction. No model, VM, host IFC parser or service writes.

The classify15 function is deliberately pure. The historical interpreter and its
environment are imported by the standalone archive CLI only, never on import.
"""
import argparse
from collections import Counter
import csv
import hashlib
import io
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
OLD = ROOT / 'runtime/generalization/experiment15'
OUT = OLD.parent / 'experiment16/forensic'
PREVIOUS = ROOT / 'experiments/minimal15'
PHYSICAL = ('unresolved physical', 'unbound token', 'direction not', 'component mismatch')
EMPTY = 'semantic goal not reducible to the measured subset'
COUNT = 'a count alone cannot verify shape or use'
NEW = 'no authority for new solids'


def classify15(log):
    """Proof of a necessary hold under *fixed* v15 B/C state, not a generative prediction.

    Only original-scope material available at the end of discover is used.
    In particular no result, review, candidate or evaluator data can change this.
    """
    t = log.get('intent')
    first = log.get('entry') or {}
    if not t:
        label = 'question' if first.get('choice') == 'wait' else 'entry not completed'
        return dict(state='entry', blocked=True, reasons=[label], candidate_dependent=False,
                    required='complete entry and obtain a frozen interpretation before any design',
                    branch='discover/entry', scope=[], quantities=[], empty=None)
    source = list(t['warnings'])
    measures = [s for s in source if s.startswith(PHYSICAL)]
    scope = [s for s in source if not s.startswith(PHYSICAL)]
    conditions = t['requirements']
    count_only = bool(conditions) and all(c['metric'] == 'count' for c in conditions)
    reasons = scope + measures
    if not conditions:
        reasons.append(EMPTY)
    if count_only:
        reasons.append(COUNT)
    if any(c['metric'] == 'unknown' for c in conditions):
        reasons.append('unresolved condition')
    state = 'warning' if source or count_only else 'empty' if not conditions else 'warning' if reasons else 'open'
    paths = []
    if scope:
        paths.append('scope:44 → evaluate:248')
    if measures:
        paths.append('quantities:133 → evaluate:266')
    if not conditions or count_only or any(c['metric'] == 'unknown' for c in conditions):
        paths.append('evaluate:308-311')
    return dict(state=state, blocked=bool(reasons), reasons=reasons, scope=scope, quantities=measures,
                empty=not conditions, candidate_dependent=not reasons,
                required=('new original interpretation or different policy, not another candidate'
                          if reasons else 'no fixed blocker shown, positive and negative tests still required'),
                branch=(', '.join(paths)+' → evaluate:315' if paths else 'not proven blocked'))


def require(test, issue):
    if not test:
        raise ValueError(issue)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def once(path, obj):
    data = obj if isinstance(obj, bytes) else (json.dumps(obj, ensure_ascii=False, indent=2,
                                 allow_nan=False, sort_keys=True)+'\n').encode()
    if path.is_file():
        require(path.read_bytes() == data, 'attempted change '+str(path))
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as f:
            f.write(data)


def export(rows):
    buf = io.StringIO(newline='')
    columns = list(dict.fromkeys(k for row in rows for k in row))
    w = csv.DictWriter(buf, fieldnames=columns)
    w.writeheader()
    for row in rows:
        values = {}
        for k, val in row.items():
            if isinstance(val, (list, dict)):
                val = json.dumps(val, ensure_ascii=False, sort_keys=True)
            if isinstance(val, str) and val.lstrip().startswith(('-', '+', '=', '@')):
                val = "'" + val
            values[k] = val
        w.writerow(values)
    return buf.getvalue().encode('utf-8-sig')


def verified(root, path, digest):
    src = root / path
    require(src.resolve().is_relative_to(root) and sha(src) == digest, 'digest '+str(path))
    return src


def original():
    lock = (OLD/'frozen.sha256').read_text('utf8').strip()
    frozen = read(verified(OLD, 'frozen.json', lock))
    for name, h in frozen['sources'].items():
        verified(ROOT, name, h)
    sealed = read(OLD/'sealed.json')
    require(sealed['freeze'] == lock, 'frozen protocol')
    return frozen, sealed


def early(t, signed):
    """Rebuild entry and the schema-adapted scope using real original-only calls."""
    from experiments.minimal15 import agent, intent
    from backend.autonomous_agent import Stopped
    folder = OLD/'jobs'/t['job_id']

    def archived(filename):
        rel = (folder/filename).relative_to(OLD).as_posix()
        return read(verified(OLD, rel, signed['jobs'][rel]))

    # The archive serializes all stages together. Never use later-stage content here.
    record = archived('result.json')
    source = {k:record[k] for k in ['request','input_sha256','selected_ids']}
    raw = {}
    def answer(stage, system, data, limit, schema):
        n = {'intent':1, 'lookup':2}[stage]
        c = record['calls'][n-1]
        body = archived(f'call-{n}.json')
        messages = body['messages']
        require(c['stage'] == stage and body['format'] == schema and messages[0]['content'] == system
                and json.loads(messages[1]['content']) == data and body['options']['seed'] == t['seed']
                and body['options']['num_predict'] <= limit, t['key']+' request mismatch')
        raw[stage] = json.loads(c['public_response'])
        return c['public_response']

    data = dict(source, key=t['key'], job_id=t['job_id'], subset=t['subset'], case=t['case'],
                arm=t['arm'], seed=t['seed'], raw=raw)
    try:
        first = intent.entry(answer, source)
    except Stopped as err:
        require(err.status == 'format_error' and not (folder/'entry.json').exists(), t['key']+' entry')
        data.update(entry_result='format_error', detail=str(err))
    else:
        require(first == archived('entry.json') == record['entry'] == record['intent_before'], t['key']+' decision')
        data.update(entry=first, entry_result=first['choice'])
        if first['choice'] != 'wait':
            before = record['survey']
            facts = dict(world_bounds=before['objects'], metres_per_unit=before['scale'])
            frozen = intent.refine(agent.per_subject(answer), first, facts, record['catalog'])
            require(frozen == archived('intent.json') == record['intent']
                    and intent.valid(frozen,source['request'],source['selected_ids'],source['input_sha256']),
                    t['key']+' frozen interpretation')
            slots = ['S'+str(i) for i in range(len(source['selected_ids']))]
            complete = bool(slots) and all(set(raw['lookup'][slot]) == set(intent.EDIT) and
                    all(q != 'no' for q in raw['lookup'][slot].values()) for slot in slots)
            data.update(intent=frozen, all_seven=complete, requested_edits=frozen['proposal']['edits'],
                        additions=frozen['additions'], plan=frozen['plan']['plan'])
    data.update(classify15(data))
    return data


def freeze():
    frozen, sealed = original()
    initial = [early(r, sealed) for r in frozen['order'] if r['arm'] in ('B','C')]
    cohort = [s for s in initial if s['case'] not in ('R1','T5')]
    selected = [s for s in cohort if s.get('intent') and s['selected_ids']]
    summary = dict(states=Counter(x['state'] for x in cohort),
                   entry=Counter(x['entry_result'] for x in cohort),
                   selected=len(selected), all_seven=sum(x['all_seven'] for x in selected),
                   blocked=sum(x['blocked'] for x in cohort),
                   cases=len(cohort), count=len(initial))
    once(OUT/'pre.json', initial)
    once(OUT/'pre.csv', export(initial))
    marker = dict(sources={s:sha(OLD/s) for s in ('frozen.json','sealed.json')},
                  policy=hashlib.sha256(Path(__file__).read_bytes().split(b'\n# END PREDESIGN\n')[0]).hexdigest(),
                  files={s:sha(OUT/s) for s in ('pre.json','pre.csv')}, summary=summary)
    once(OUT/'pre-sealed.json', marker)
    print(summary)

# END PREDESIGN

def packed():
    page = OLD/'viewer/index.html'
    html = page.read_text('utf8')
    data = json.loads(html.split('<script type="application/json" id="records">',1)[1].split('</script>',1)[0])
    for f in ('check','manifest'):
        require(sha(page) == read(OLD/f'viewer/{f}.json')['index_sha256'], 'viewer hash')
    require(sha(OLD/'frozen.json') == data['lock'], 'viewer input')
    for key, h in data['hashes'].items():
        verified(OLD, 'summary/'+key+'.json',h)
    return {r['key']:r for r in data['runs']}


def archive():
    index = read(OLD/'evidence-sha256.json')
    for relative, stamp in index.items():
        verified(OLD, relative, stamp)
    frozen, seal = original()
    for section in ('jobs','artifacts'):
        for rel, h in seal[section].items():
            require(index[rel] == h, 'job or scene not sealed')
    early_seal = read(OUT/'pre-sealed.json')
    require(early_seal['policy']==hashlib.sha256(Path(__file__).read_bytes().split(
        b'\n# END PREDESIGN\n')[0]).hexdigest(),'changed preselection policy')
    for group, base in [('files',OUT),('sources',OLD)]:
        for rel, h in early_seal[group].items():
            verified(base,rel,h)
    d = OLD/'dialogue'
    for rel,h in read(d/'sealed.json')['files'].items():
        verified(d, rel, h)
    plan, wait, scored = (read(d/f'{k}.json') for k in ('plan','wait','score'))
    follow = read(d/'jobs'/plan['uid']/'result.json')
    link = follow['entry']['parent']
    require(plan['hashes']['main']==sha(OLD/'sealed.json') and plan['hashes']['before']==wait['source']
            and link['prior']==sha(d/'wait.json') and link['question']==wait['question']
            and link['answer']==plan['answer'] and follow['entry']['version']==2
            and scored['linked'] and scored['summary']['job_id']==plan['uid'], 'separate reply drift')
    require(sha(PREVIOUS/'dialogue.ps1') == plan['hashes']['source'], 'supplement code')
    return frozen, dict(evidence=len(index), sealed_jobs=len(seal['jobs']), artifacts=len(seal['artifacts']),
                        dialogue=scored['summary'], pre=early_seal['summary'])


def rights_map(mapping):
    return {k:sorted(v) for k,v in sorted(mapping.items()) if v}


def review(t, j, e0, probe, current, event, label, truth):
    from experiments.minimal15 import agent, binding, intent
    n = current['control']['call']
    c = j['calls'][n-1]
    file = OLD/'jobs'/j['job_id']/f'call-{n}.json'
    packet = json.loads(read(file)['messages'][1]['content'])
    raw = json.loads(c['public_response'])
    m = probe['measurement']
    ledger, reconstructed = agent.earlier.linked_input(j['request'],j['selected_ids'],probe,j['catalog']['frames'])
    require(all(packet[k]==v for k,v in reconstructed.items()) and c['stage']=='observe' and
            n==event['call'] and sha(file)==event['call_sha256'], 'packet mismatch')
    bound = binding.evaluate(ledger,packet,m,raw,j['intent'],True,True)
    for r in bound['coverage']:
        r['probes'] = list(r['probes'])
    bound = json.loads(json.dumps(bound))
    item = dict(raw, unknown=bound['warnings'], **{k:bound[k] for k in ('reason','effective','violations','coverage')})
    effective, reason = agent.earlier.bounded_update(item,True,ledger,c['remaining'])
    require(bound==current['binding']==event['binding'] and effective==current['effective']==event['effective']
            and current['action']==event['model_action']==raw['action'], str([t['key'],effective,current['effective'], {key:(str(val)[:120],str(current['binding'][key])[:120]) for key,val in bound.items() if val!=current['binding'][key]}]))
    warnings = bound['warnings']
    fixed = e0['reasons']
    require(all(w in warnings for w in fixed), 'lost pre-design warning')
    s = e0['intent']
    rejected = [w for w in s['warnings'] if w.startswith('unsupported grant: ')]
    observed = rights_map(bound['rights']['observed'])
    proposed = rights_map(intent.authority(s))
    expected = rights_map(truth['allowed'])
    frames = [m['details'][side]['supplement']['frames'] for side in ('original','candidate')]
    orientation = {}
    for obj in j['selected_ids']:
        a,b = (d.get(obj) for d in frames)
        if a and b:
            orientation[obj] = dict(same_rotation=all(abs(a['T'][i][q]-b['T'][i][q])<1e-7
                          for i in range(3) for q in range(3)), same_local=a['local']==b['local'],
                          shift=[round(b['T'][i][3]-a['T'][i][3],8) for i in range(3)])
    only_rejected = (bool(warnings) and set(warnings)==set(rejected) and not bound['violations']
                     and raw['action']=='finish')
    two = (raw['action']=='finish' and set(warnings)=={EMPTY,NEW} and not bound['violations'])
    return dict(key=t['key'],case=t['case'],attempt=probe['attempt'],source=j['input_sha256'],
                candidate=probe['candidate_sha256'],measured=m['job_ids'],outcome=label,
                proposal=s['proposal']['edits'],granted=proposed,observed=observed,expected=expected,
                grant_observation_truth_match=observed==proposed==expected,frame_checks=orientation,
                graph=m['extra']['scoped_graph_unchanged'],has_new=bool(ledger['new_count']),
                additions=s['additions'],new_expected=truth['new'],original_noneditable=truth['protected'],
                plan=s['plan']['plan'],intent=s['seal'],call=n,action=raw['action'],effective=effective,
                controller_reason=reason,remaining=c['remaining'],actual=current['control'].get('actual'),
                raw_citations=raw['checks'],Q0=[(i,packet['facts'][i]['measure']) for r in raw['checks']
                if r['part']=='Q0' for i in r['refs']],conditions=bound['checks'],prior=fixed,
                retained=[w for w in fixed if w in warnings],warnings=warnings,violations=bound['violations'],
                independent_confirmations=sum(r['state']=='supported' for r in bound['checks']),
                invalid_endpoint_queries=[r for r in ledger['questions'] if r['scope']=='invalid_endpoints'],
                sensitivity_rejected_only=only_rejected,sensitivity_empty_and_new_only=two)


def category(j, candidates, choice):
    good = [r['attempt'] for r in candidates if r['outcome']=='met']
    if not j['attempts']:
        if j['status']=='needs_info':
            return 'asked'
        if j['status']=='format_error':
            return 'entry_error'
        return 'other_pre'
    if not candidates:
        return 'no_ifc'
    if not good:
        return 'all_miss'
    if choice['selected'] not in good:
        return 'not_chosen'
    return 'delivered' if choice['normal'] else 'withheld'


def verify_job(t, j, choice, display, report, scored, attempts, calls, events):
    key = t['key']
    require(j['job_id']==display['jobId']==report['job_id']==t['job_id'] and j['request']==display['request']
            and j['selected_ids']==display['selectedIds'] and j['status']==report['status']==display['status']
            and choice['normal']==report['normal']==display['selection']['normal']
            and choice['selected']==report['selected']==display['selection']['chosen']
            and not choice['verified_for_approval'] and not j.get('verified_for_approval'),key+' origin')
    require(j.get('intent')==display.get('scope') and j.get('entry')==display.get('entry'),key+' archived state')
    require(len(display['attempts'])==len(attempts) and len(calls)==len(j['calls'])==display['totals']['calls'],
            key+' count')
    for i,(line,c) in enumerate(zip(calls,j['calls']),1):
        require(line['public_response'] in (None,c['public_response']) and c['stage']==line['stage'] and
                sha(OLD/'jobs'/j['job_id']/f'call-{i}.json')==line['request_sha256'],key+' request')
    result = []
    for a,visible in zip(attempts,display['attempts']):
        n = a['attempt']
        require(a['status']==visible['status'] and n==visible['n'] and a['outcome']==visible['score'],key+' verdict')
        if n>len(j['attempts']):
            require(not a['ifc'] and not visible['frame'],key+' missing candidate')
            continue
        probe = j['attempts'][n-1]
        require(probe['code_sha256']==a['code_sha256']==visible['codeHash']==sha(
            OLD/'jobs'/j['job_id']/f'code-{n}.py'),key+' code')
        summary = [ev for ev in events if ev['attempt']==n]
        obs = probe.get('self_observations',[])
        require(len(summary)==len(obs)==len(visible['review']),key+' missing review')
        for event,r,d in zip(summary,obs,visible['review']):
            require(event==d['event'] and r['effective']==event['effective']==d['effective'] and
                    r['action']==d['action'] and r.get('binding',{})==event['binding'], key+' review')
        if not probe.get('candidate_sha256'):
            require(not visible['frame'] and not a['ifc'],key+' extra scene')
            continue
        row, = [s for s in scored['attempts'] if s['attempt']==n]
        view = OLD/'views'/f'{key}-{n}'
        require(sha(view/'candidate.ifc')==row.get('ifc',row.get('candidate_sha256'))==probe['candidate_sha256']
                ==visible['frame']['hash']==a['ifc'] and sha(view/'scene.json')==visible['frame']['sceneHash']
                and sha(view/'measured.json')==a['measurement_sha256']==row['measurement_sha256']
                and row['outcome']==a['outcome'] and probe['runner']['verification']['status']=='passed'
                and not probe['runner']['resource_violation'], key+' measurement')
        result.append(row)
    good = [r['attempt'] for r in result if r['outcome']=='met']
    selected = choice['selected'] in good
    require(bool(good)==report['ever_met'] and selected==report['selected_met'] and
            bool(choice['normal'] and selected)==report['normal_met']==display['normalMet'],key+' delivered')
    if choice['normal']:
        last = j['attempts'][-1]
        obs = last['self_observations'][-1]
        require(j['status']=='candidate_only' and last['attempt']==choice['selected'] and
                obs['effective']==obs['action']=='finish' and last['candidate_sha256']==choice['candidate_id'],
                key+' false label')
    return result

def score():
    frozen, stats = archive()
    pre = {i['key']:i for i in read(OUT/'pre.json')}
    valid = packed()
    table = {name:read(OLD/f'summary/{name}.json') for name in ('attempts','calls','jobs','review_chain')}
    truth = read(OLD/'transfer/truth.json')
    audit, history = [], []
    for t in frozen['order']:
        k = t['key']
        work = OLD/'jobs'/t['job_id']
        j, choice = read(work/'result.json'), read(work/'selection.json')
        folder = OLD if t['subset']=='main' else OLD/'transfer'
        scored = read(folder/'evaluation'/f'{k}.json')
        rel = {name:[r for r in rows if r['key']==k] for name, rows in table.items()}
        report, = rel['jobs']
        candidates = verify_job(t,j,choice,valid[k],report,scored,rel['attempts'],rel['calls'],rel['review_chain'])
        special = t['case'] in ('R1','T5')
        audit.append(dict(**t, design=not special, state=pre[k]['state'] if k in pre else None,
            eligible=len(candidates),ever_met=report['ever_met'],selected=choice['selected'],
            selected_met=report['selected_met'],normal=report['normal'],delivered=report['normal_met'],
            outcome=j['status'] if special else category(j,candidates,choice),input_sha256=j['input_sha256'],
            actual=[(s['attempt'],s.get('ifc',s.get('candidate_sha256')),s['outcome']) for s in candidates]))
        if k not in pre:
            continue
        e0 = pre[k]
        if e0['state']=='entry':
            require(not j['attempts'], k+' unexpected design')
            continue
        require(e0['intent']==j['intent'], k+' changed intent')
        for candidate in candidates:
            attempt = j['attempts'][candidate['attempt']-1]
            require(bool(attempt['self_observations']), k+' missing observation')
            for obs in attempt['self_observations']:
                event, = [ev for ev in rel['review_chain'] if ev['call']==obs['control']['call']]
                history.append(review(t,j,e0,attempt,obs,event,candidate['outcome'],truth[str(t['case'])]))
    design = [a for a in audit if a['design']]
    group = [a for a in design if a['state']]
    compare = [r for r in history if r['case'] not in ('R1','T5')]
    stats.update(jobs=len(audit), design=Counter(s['outcome'] for s in design),
                 states={x:[len(z),sum(s['selected_met'] for s in z),sum(s['delivered'] for s in z)]
                         for x in ('entry','warning','empty','open') for z in [[s for s in group if s['state']==x]]},
                 attempts=len(table['attempts']),calls=len(table['calls']), reviews=len(table['review_chain']),
                 design_bc_eligible=len(compare), design_bc_jobs=len({r['key'] for r in compare}),
                 warning_unchanged=sum(r['prior']==r['retained'] for r in compare),
                 only_rejected=[r['key'] for r in compare if r['sensitivity_rejected_only']],
                 two=[(r['key'],r['outcome']) for r in compare if r['sensitivity_empty_and_new_only']])
    print({k:v for k,v in stats.items() if k not in ('pre','dialogue')})
    return stats, audit, history

def map_point(transform, local, units=1.):
    """Rigid placement in metres. Convert local length units independently."""
    return [transform[i][3]+sum(transform[i][j]*local[j]*units for j in range(3)) for i in range(3)]


def origin_for(transform, local_anchor, target_world, units=1.):
    pos = map_point(transform,local_anchor,units)
    return [row[3]+goal-actual for row,goal,actual in zip(transform,target_world,pos)]


def coordinate_evidence(frozen):
    # Diagnostics of previously released code only. Never fed to design or evaluation.
    facts = read(OLD/'transfer/truth.json')
    keys = {t['key']:t for t in frozen['order']}
    results = []
    for k in ('A-N5-404','A-N6-404','B-T4-101'):
        t = keys[k]
        work = OLD/'jobs'/t['job_id']
        j = read(work/'result.json')
        a = j['attempts'][-1]
        file = verified(work,f"code-{a['attempt']}.py",a['code_sha256'])
        lines = file.read_text('utf8').splitlines()
        n = max(i for i,c in enumerate(j['calls'],1) if c['stage'] in ('submit','repair'))
        call = read(work/f'call-{n}.json')
        api = json.loads(call['messages'][1]['content'])['api']['api']
        view = OLD/'views'/f"{k}-{a['attempt']}"
        geo = read(view/'measured.json')['items']
        outcome = read(OLD/'transfer/evaluation'/f'{k}.json')['attempts'][-1]
        m = a['measurement']
        values = {(v['subject'],v['kind']):v['value'] for v in facts[t['case']]['facts']}
        ids = sorted(outcome['added'],key=lambda uid:geo[uid]['matrix'][2][3])
        for index, gid in enumerate(ids):
            T = geo[gid]['matrix']
            if len(ids)==2:
                slot = ('lower','upper')[index]
                length,width,_ = values[slot,'dimensions']
                local_anchor = [length/2,width/2,0]
                target = [*values['lower','xy'],0]
                if index:
                    target[0]+=values['upper','relative_x']
                    target[2]=values['lower','dimensions'][2]
            else:
                slot = 'new'
                local_anchor = [0,0,0]
                target = [*values[slot,'xy'],0]
            predicted = map_point(T,local_anchor)
            measured = [*m['extra']['objects'][gid]['xy_center_m'],m['details']['candidate']['items'][gid]['min'][2]]
            require(max(abs(x-y) for x,y in zip(predicted,measured))<1e-6,k+' mismatch between placement and mesh')
            results.append(dict(key=k,attempt=a['attempt'],slot=slot,uid=gid,code=sha(file),
                source=file.relative_to(OLD).as_posix(),ifc=a['candidate_sha256'],measurement=sha(view/'measured.json'),
                source_lines={str(i):s for i,s in enumerate(lines,1) if re.search(r'pose\(|s\.(?:box|extrude|polygon|product|disk)\(|world_min',s)},
                api={x:y for x,y in api.items() if x in ('s.product','pose','s.disk','s.box','s.extrude','s.polygon')},
                target=target,actual=measured,delta=[round(a-b,8) for a,b in zip(measured,target)],
                placement=T,local_anchor=local_anchor,predicted=predicted,
                origin_needed=origin_for(T,local_anchor,target),unmet=outcome['unmet']))
    return results


def publish():
    stats,audit,history=score()
    frozen,_=original()
    groups = dict(jobs=audit,reviews=history,coordinates=coordinate_evidence(frozen))
    files=[]
    for group,rows in groups.items():
        once(OUT/f'{group}.json',rows)
        once(OUT/f'{group}.csv',export(rows))
        files += [f'{group}.json',f'{group}.csv']
    once(OUT/'audit.json',dict(**stats,hashes={s:sha(OUT/s) for s in files+['pre-sealed.json']}))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('stage',choices=['freeze','score'])
    opts=parser.parse_args()
    (freeze if opts.stage=='freeze' else publish)()
