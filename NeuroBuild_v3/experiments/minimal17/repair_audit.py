"""Read-only trace of the evidence actually present at the v16 repair boundary."""
import json
from .repair import OLD, KEYS, core, digest, prior, read, require
from .repair_feedback import subtract


def placement(row):
    return [axis[3] for axis in row['matrix'][:3]]


def before_after(key, trial, measurements, verdict):
    objects = measurements['items']
    checks = []
    for condition in verdict['checks']:
        op, val = condition['requirement'], condition['observed']
        name, uid = op['metric'], val.get('observed_id')
        entry = dict(metric=name, uid=uid, reference=op.get('reference'),
                     expected=op['expected'], observed=val['value'], state=condition['state'])
        if name in ('center','gap','aligned'):
            obj = objects[uid]
            lo, hi = obj['min'], obj['max']
            center = [round((a+b)/2,8) for a,b in zip(lo,hi)]
            entry.update(origin=placement(obj), min=lo, max=hi, center=center)
            if name=='center':
                require(obj['box_faces'] and obj['closed'], 'not rectangular')
                extent = subtract(hi,lo)
                entry.update(bottom=center[:2]+[lo[2]], size=extent,
                             error=subtract(center[:2],op['expected']),
                             half=[round(w/2,8) for w in extent[:2]],
                             support=obj['contact_m2'])
                require(center[:2]==val['value'], 'independent center mismatch')
            else:
                ref = objects[op['reference']]
                offset = round(center[1]-(ref['min'][1]+ref['max'][1])/2,8)
                entry.update(reference_origin=placement(ref), reference_min=ref['min'],
                    reference_max=ref['max'], signed_y=offset, overlap_y=round(
                        min(hi[1],ref['max'][1])-max(lo[1],ref['min'][1]),8))
                if name=='gap':
                    gap = lo[0]-ref['max'][0] if op['direction']==1 else ref['min'][0]-hi[0]
                    require(abs(gap-val['value'][0])<1e-6,'gap mismatch')
                else:
                    require(abs(offset-val['value'][0])<1e-6,'alignment mismatch')
        checks.append(entry)
    return dict(key=key, attempt=trial['attempt'], checks=checks, violations=verdict['violations'],
                candidate=trial['candidate_sha256'], code=trial['code_sha256'],
                extra_roots=measurements.get('new_roots'), rights=verdict['rights']['observed'])


def audit(archive):
    registry = 'evidence-sha256.json'
    evidence = read(OLD/registry)
    archive.used[registry] = digest((OLD/registry).read_bytes())
    def verified(name):
        raw = (OLD/name).read_bytes()
        require(evidence[name]==digest(raw), 'old evaluation hash mismatch')
        archive.used[name] = digest(raw)
        return json.loads(raw)
    rows, calls = [], []
    verified('views/base/measured.json')
    for key in KEYS+('V-D2-606',):
        data = archive.result(key)
        for trial in data['attempts']:
            if not trial.get('candidate_sha256'):
                continue
            n = trial['attempt']
            view = f'views/{key}-{n}/'
            blob = archive.blob(view+'candidate.ifc')
            require(digest(blob)==trial['candidate_sha256'], 'unbound previous candidate')
            m = verified(view+'measured.json')
            require(m['sha256']==digest(blob), 'wrong measurement')
            _,_,v = prior.verifier.assess(data['intent'], trial)
            rows.append(before_after(key,trial,m,v))
        if key not in KEYS:
            continue
        for n,c,body,msg in archive.calls(key):
            if c['stage']!='repair':
                continue
            i = c['attempt']-1
            previous = msg['previous']
            trial = data['attempts'][i-1]
            old = trial['self_observations'][-1]
            code = archive.job(key,f'code-{i}.py')
            require(digest(code)==trial['code_sha256'] and code.decode().endswith(previous['code_tail'])
                and previous['self_observation']==old['evidence']
                and previous['measured_conflicts']==old['violations']
                and previous['prior_candidate']==trial['candidate_sha256'], 'v16 feedback lineage')
            ledger,_,verdict = prior.verifier.assess(data['intent'],trial)
            brief = previous['prior_evidence']
            require(prior.earlier.decision.brief(ledger,2100)==brief and
                verdict['violations']==previous['measured_conflicts'], 'v16 brief mismatch')
            submitted = digest(core.public_code(c['public_response']).encode())
            observed = previous.get('observed') or {}
            deltas = [q['facts']['delta_centers_a_to_b'] for q in brief['questions']
                      if 'delta_centers_a_to_b' in q.get('facts',{})]
            calls.append(dict(key=key,call=n,attempt=i,request_bytes=len(body['messages'][1]['content'].encode()),
                source_chars=len(code.decode()),tail_chars=len(previous['code_tail']),
                brief_bytes=len(core.compact(brief).encode()), omitted=brief['omitted'],
                excerpt_only=previous['excerpt_only'], truncated=[k for k,v in previous.items()
                    if isinstance(v,dict) and v.get('truncated')], bounds=observed.get('changed'),
                previous_keys=list(previous), description=previous['self_observation'],
                brief_observations=brief['observations'], conflicts=previous['measured_conflicts'],
                delta_centers_a_to_b=deltas, box_api=msg['api']['api'].get('s.box'),
                returned_code_sha256=submitted, duplicate=submitted==digest(code),
                executed=any(t['code_sha256']==submitted and t['attempt']==i+1 and t.get('runner')
                             for t in data['attempts'])))
    return dict(rows=rows,calls=calls)
