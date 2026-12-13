"""Separate, post-seal adjudication only. Uses the unchanged experiment 16 evaluators."""
from math import hypot
from types import FunctionType
from experiments.minimal16 import evaluate, transfer
from experiments.minimal15.forensic import mesh
from .repair import (LAB, OLD, WORK, ARMS, KEYS, require, frozen, sha, check, hashes, read,
                     write, ready, core, digest, payload)
from .repair_feedback import subtract, transpose_rotate


def baseline(pair):
    return (read(OLD/'views/base/measured.json') if type(pair['case']) is int
            else transfer.base(pair['case']))


def verdict(module, pair, m):
    base = baseline(pair)
    require(base['sha256']==pair['input_sha256']==m['input_sha256'], 'base drift')
    if m.get('unverified'):
        return dict(outcome='unverified',error=m['unverified'])
    case = pair['case']
    if type(case) is int:
        try:
            checks = module.measure_checks(case,base,m,pair['payload']['selected_guids'])
        except (KeyError, TypeError, IndexError, ValueError, ArithmeticError) as exc:
            return dict(outcome='unverified',error=str(exc)[:120])
        return dict(outcome=checks['verdict'],checks=checks)
    return transfer.score(case,base,m)


def checks_of(report):
    out = {}
    if 'checks' in report:
        for section in ('common','request_proxies','study_assumptions'):
            for k,v in report['checks'][section].items():
                out[section+'.'+k] = v
    if 'required' in report:
        out.update(report['required'])
        stable = report['conservative']
        clearance = [v for k,v in stable.items() if k.endswith('_clear')]
        if clearance:
            out['all_clear'] = all(clearance)
        out.update({k:v for k,v in stable.items() if not k.endswith('_clear')})
    return out


def error(pair, report, m):
    # No hidden targets are accessed by the model. Values here are post-seal only.
    case, values = pair['case'],report.get('values',{})
    if type(case) is int:
        if case != 4:
            return None
        uid, = pair['payload']['selected_guids']
        if uid not in m['items']:
            return None
        before = baseline(pair)['items'][uid]
        return subtract(subtract(m['items'][uid]['min'],before['min']), [0,-.65,0])
    if '1_geometry' in values and '2_geometry' in values:
        differences = []
        for tag in ('1_geometry','2_geometry'):
            v = values[tag]
            differences.extend(subtract(v['bottom_center'],v['goal']['xy']+[v['goal']['z']]))
        return differences
    if 'face_gap' in values:
        return subtract([values['face_gap'],values['y_difference']], [.8,0])
    if 'target_world_delta' in values:
        matrix = baseline(pair)['items'][transfer.TABLE]['matrix']
        return transpose_rotate(matrix,subtract(values['placement_delta'],values['target_world_delta']))
    return None


def summarize(pair, report, m):
    values = report.get('values',{})
    numeric = error(pair,report,m)
    return dict(outcome=report['outcome'], flags=checks_of(report), error_m=numeric,
                norm_m=round(hypot(*numeric),8) if numeric is not None else None,
                mesh=mesh(m), candidate=m['sha256'],
                diagnostics=values or report.get('checks',{}).get('facts',{}),
                added_roots=m.get('new_roots',{}), protected=report.get('checks',{}).get('protected'))


def compare(before,after):
    old, new = before['flags'],after['flags']
    a, b = before['norm_m'],after['norm_m']
    trend = None
    if a is not None and b is not None:
        trend = 'down' if b<a-1e-6 else 'up' if b>a+1e-6 else 'same'
    return dict(trend=trend, lost=sorted(k for k,v in old.items() if v and not new.get(k)),
        gained=sorted(k for k,v in new.items() if v and not old.get(k)),
        sameness='same_ifc' if before['candidate']==after['candidate'] else
                 'same_mesh' if before['mesh']==after['mesh'] else 'different_mesh')


def fresh(module,pair,rec,view):
    require(core.DATA==LAB and module.LAB==WORK, 'wrong probe bindings')
    base = baseline(pair)
    ready()
    if type(pair['case']) is int:
        output = module.assess(view,rec,dict(case=pair['case'],
                             selected_ids=pair['payload']['selected_guids']),base)
    else:
        # Isolate the assessor's only output directory. All source baseline reads stay in 16.
        fn = transfer.observe
        observe = FunctionType(fn.__code__,dict(fn.__globals__,LAB=WORK))
        output = observe(dict(key=view[:-2],case=pair['case']),rec,base)
    write(WORK/'grades'/(view+'.json'),output)
    return output


def grade(module, row, pair, initial, verify_only):
    path = WORK/'jobs'/row['job_id']
    data = read(path/'result.json')
    calls, attempts = data['calls'], data['attempts']
    require(data['paired_replay']==row and data['input_sha256']==pair['input_sha256']
            and data['prior_candidate']==pair['candidate_sha256'] and not data['verified_for_approval']
            and len(calls)<=1 and len(attempts)<=1, 'identity, publication or budget drift')
    rec = attempts[0] if attempts else {}
    call = calls[0] if calls else {}
    if calls:
        msg = read(path/'call-1.json')
        require(call['stage']=='repair' and msg['options']==dict(core.OPTIONS,seed=pair['seed'],
            num_predict=pair['num_predict']) and msg['messages'][0]['content']==pair['system']
            and msg['messages'][1]['content']==core.compact(payload(pair,row['arm'])), 'prompt drift')
    if attempts:
        require(sha(path/'code-1.py')==rec['code_sha256']==digest(
            core.public_code(call['public_response']).encode()), 'code provenance')
    runner = rec.get('runner',{})
    valid = bool(rec.get('candidate_sha256') and runner.get('status')=='succeeded'
                 and runner['verification']['status']=='passed' and not runner['resource_violation'])
    item = dict(row,status=data['status'], calls=len(calls), generated=call.get('eval_count'),
        prompt=call.get('prompt_tokens'), inference_ms=call.get('duration_ms'),
        eval_ms=round(call.get('eval_duration',0)/1e6), total_ms=data['duration_ms'],
        code=rec.get('code_sha256'), duplicate=rec.get('code_sha256')==pair['code_sha256'],
        execution_ms=runner.get('duration_ms'), valid=valid, error=rec.get('error') or data.get('error'),
        before=initial, after=None, outcome='unverified' if valid else 'no_ifc', judge_ms=None)
    if not valid or data['status']!='measured':
        return item
    view = row['job_id']+'-1'
    report = read(WORK/'grades'/(view+'.json')) if verify_only else fresh(module,pair,rec,view)
    m = read(WORK/'views'/view/'measured.json')
    require(m['sha256']==rec['candidate_sha256']==sha(WORK/'views'/view/'candidate.ifc'), 'artifact drift')
    item.update(judge_ms=m.get('duration_ms'),outcome=report['outcome'])
    if m.get('unverified') or not ('checks' in report or 'required' in report):
        return dict(item,error=report.get('error','independent measurement unavailable'))
    reproduced = verdict(module,pair,m)
    require(report['outcome']==reproduced['outcome'] and checks_of(report)==checks_of(reproduced),
            'independent score drift')
    after = summarize(pair,report,m)
    return dict(item,after=after,**compare(initial,after))


def totals(rows):
    return dict(n=len(rows), calls=sum(x['calls'] for x in rows),
        valid=sum(x['valid'] for x in rows), code=sum(bool(x['code']) for x in rows),
        met=sum(x['outcome']=='met' for x in rows),
        order={k or 'unknown':sum(x.get('trend')==k for x in rows) for k in ('down','same','up',None)},
        lost=sum(bool(x.get('lost')) for x in rows),
        same={k:sum(x.get('sameness')==k for x in rows)
              for k in ('same_ifc','same_mesh','different_mesh')},
        **{k:sum(x[k] or 0 for x in rows) for k in
           ('inference_ms','execution_ms','total_ms','judge_ms','generated','prompt')})


def score(verify_only=False):
    plan = frozen()
    check(WORK,read(WORK/'sealed.json')['files'])
    if verify_only:
        check(WORK,read(WORK/'grades.sha256.json'))
    module = evaluate.previous.scorer()
    module.LAB = WORK
    require(read(OLD/'inputs.json')==read(module.OLD/'inputs.json'), 'unbound main corpus')
    if not verify_only:
        write(WORK/'inputs.json',read(OLD/'inputs.json'))
    rows = []
    for row in plan['order']:
        pair = read(WORK/'inputs'/(row['key']+'.json'))
        old = read(OLD/'views'/(pair['origin']+'-1')/'measured.json')
        require(old['sha256']==pair['candidate_sha256'], 'wrong starting candidate')
        initial = summarize(pair,verdict(module,pair,old),old)
        require(initial['outcome'] in ('failed','partial'), 'starting candidate already passes')
        item = grade(module,row,pair,initial,verify_only)
        rows.append(item)
        print(row['key'],row['arm'],item['outcome'],item.get('trend'),flush=True)
    result = dict(rows=rows, primary={k:totals([x for x in rows if x['arm']==k and x['key'] in KEYS])
                                      for k in ARMS})
    if verify_only:
        require(result==read(WORK/'summary.json'),'summary drift')
    else:
        write(WORK/'summary.json',result)
        files = [WORK/'summary.json',WORK/'inputs.json',WORK/'sealed.json',
                 *(WORK/'grades').glob('*.json'),*(WORK/'views').glob('*/*.json')]
        write(WORK/'grades.sha256.json',hashes(WORK,files))
    check(WORK,read(WORK/'sealed.json')['files'])
    print(result['primary'])
