"""Study 17 §5.2. Pair preparation is offline. Only run uses the designer."""
from pathlib import Path
from uuid import uuid4
import argparse
import json
from .protocol import (LAB, OLD, ROOT, HERE, core, vm, identity, ready, digest,
                       read, write, utc)
from experiments.minimal16 import agent as prior, boundary
from .repair_feedback import feedback

WORK = LAB/'repair'
KEYS = ('V-D3-606', 'V-D4-606', 'V-N7-404', 'V-N8-404',
        'V-4-101', 'V-1-101', 'V-4-303', 'V-4-202')
AUX = 'V-D1-606'
SUBSTITUTE = 'V-D2-606'
ARMS = ('original', 'residual')
FILES = ('protocol.py', 'repair.py', 'repair_feedback.py', 'repair_audit.py',
         'repair_score.py', 'test_repair.py')


def require(value, note):
    if not value:
        raise ValueError(note)


def sha(path):
    return digest(path.read_bytes())


def hashes(root, paths):
    return {p.relative_to(root).as_posix():sha(p) for p in sorted(paths)}


def check(root, files):
    for file, checksum in files.items():
        require(sha(root/file) == checksum, 'hash mismatch '+file)


def once(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(content)


class Archive:
    def __init__(self):
        seal = read(OLD/'sealed.json')
        require(seal['freeze'] == sha(OLD/'frozen.json'), 'source freeze')
        self.sealed = {**seal['jobs'], **seal['artifacts']}
        self.frozen = read(OLD/'frozen.json')
        self.index = {row['key']:row for row in self.frozen['order']}
        self.used = {p:sha(OLD/p) for p in ('frozen.json','sealed.json')}

    def blob(self, path):
        name = Path(path).as_posix()
        content = (OLD/name).read_bytes()
        require(digest(content) == self.sealed.get(name), 'unsealed input '+name)
        self.used[name] = digest(content)
        return content

    def job(self, key, file='result.json'):
        return self.blob('jobs/'+self.index[key]['job_id']+'/'+file)

    def result(self, key):
        data = json.loads(self.job(key))
        row = self.index[key]
        require(row['arm']=='V' and row['seed']==data['seed'] and row['job_id']==data['job_id'],
                'identity drift')
        return data

    def input(self, key):
        case = self.index[key]['case']
        path = 'base.ifc' if isinstance(case,int) else 'transfer/baseline/'+case+'/candidate.ifc'
        raw = (OLD/path).read_bytes()
        require(digest(raw)==self.result(key)['input_sha256'], 'baseline mismatch')
        self.used[path] = digest(raw)
        return path

    def calls(self, key):
        for n, c in enumerate(self.result(key)['calls'], 1):
            if c['stage'] in ('submit','repair'):
                data = json.loads(self.job(key, f'call-{n}.json'))
                yield n, c, data, json.loads(data['messages'][1]['content'])


def reconstruct(data, alternate, rec, source, msg, ledger, verdict):
    """Additional rotated-axis probe. Never count this invented fork as an observed failure."""
    require(all(data[k] == alternate[k] for k in ('seed','input_sha256','revision','selected_ids')),
            'incompatible rotation controls')
    stub = object.__new__(prior.Job)
    stub.measured = True
    stub.result = dict(history=alternate['history'][:1])
    prev = stub.retry_data(rec, source, alternate['static'][0])
    prev.pop('independent')
    prev.pop('conflicts')
    prev.update(prior_candidate=prev.pop('discarded'), source_length=len(source),
                prior_evidence=prior.earlier.decision.brief(ledger,2100),
                measured_conflicts=verdict['violations'], unknown=ledger['uncertain'][:3],
                excerpt_only=len(prev['code_tail']) < len(source))
    return dict(msg, previous=prev)


def prepare(archive, key):
    data = archive.result(key)
    origin = SUBSTITUTE if key==AUX else key
    alternate = archive.result(origin)
    rec = alternate['attempts'][0]
    require(rec['attempt']==1 and rec['runner']['verification']['status']=='passed'
            and not rec['runner']['resource_violation'], 'invalid previous candidate')
    source = archive.job(origin, 'code-1.py')
    require(digest(source) == rec['code_sha256'], 'source mismatch')
    source = source.decode()
    cand = archive.blob('views/'+origin+'-1/candidate.ifc')
    require(digest(cand) == rec['candidate_sha256'], 'candidate mismatch')
    boundary.enforce(data['request'], rec, data['input_sha256'], selected=data['selected_ids'])
    scope = data['intent']
    ledger, _, verdict = prior.verifier.assess(scope,rec)
    require(not verdict['passed'] and verdict['violations'], 'not a measured conflict')
    prior_call = 'submit' if key == AUX else 'repair'
    n, c, body, msg = next(row for row in archive.calls(key) if row[1]['stage']==prior_call)
    system = (prior.earlier.minimal.WRITE+prior.v12.TYPED).rsplit(
        'Analyse previous failures',1)[0]+prior.earlier.v13.UPDATE
    if key==AUX:
        msg = reconstruct(data,alternate,rec,source,msg,ledger,verdict)
    else:
        require(c['attempt']==2 and system==body['messages'][0]['content']
                and core.compact(msg)==body['messages'][1]['content'], 'not original repair input')
    prev = msg['previous']
    require(msg['request']==scope['request']==data['request'] and
            msg['selected_guids']==scope['selection']==data['selected_ids'] and
            msg['original_hash']==scope['base']==data['input_sha256'] and
            msg['revision']==data['revision'] and prev['prior_candidate']==digest(cand) and
            prev['base']=='original' and prev['source_length']==len(source) and
            source.endswith(prev['code_tail']) and prev['excerpt_only']==(source!=prev['code_tail']) and
            msg['metres_per_unit']==data['catalog']['unit'] and
            prev['measured_conflicts']==verdict['violations'], 'mismatched first failure')
    packet = feedback(scope,rec,verdict,msg['metres_per_unit'])
    improved = dict(msg, measured_residuals=packet)
    cap = min(body['options']['num_predict'], core.OPTIONS['num_ctx']-256-len(system.encode())
              -len(core.compact(improved).encode()))
    require(cap >= 1200 and body['options']==dict(core.OPTIONS,seed=data['seed'],
            num_predict=body['options']['num_predict']), 'insufficient context or options drift')
    return dict(key=key, origin=origin, case=archive.index[key]['case'], auxiliary=key==AUX,
                old_call=n, old_limit=body['options']['num_predict'], num_predict=cap,
                base_path=archive.input(key), input_sha256=data['input_sha256'],
                code_sha256=rec['code_sha256'], candidate_sha256=digest(cand),
                candidate_only_ids=rec['measurement']['extra']['assembly']['ids'],
                seed=data['seed'], system=system, payload=msg, increment=packet)


def payload(pair, arm):
    require(arm in ARMS, 'unknown arm')
    return (pair['payload'] if arm==ARMS[0] else
            dict(pair['payload'], measured_residuals=pair['increment']))


def freeze():
    from .repair_audit import audit
    require(not (WORK/'frozen.json').exists(), 'already frozen')
    archive = Archive()
    check(ROOT,archive.frozen['sources'])
    pairs = [prepare(archive,key) for key in (*KEYS,AUX)]
    write(WORK/'audit.json',audit(archive))
    files = [WORK/'audit.json']
    order = []
    for i, p in enumerate(pairs):
        path = WORK/'inputs'/(p['key']+'.json')
        write(path,p)
        files.append(path)
        for arm in ARMS[::1 if i%2==0 else -1]:
            msg = payload(p,arm)
            order.append(dict(key=p['key'], arm=arm, job_id=uuid4().hex,
                bytes=len(core.compact(msg).encode()), message_sha256=digest(core.compact(msg).encode()),
                seed=p['seed'], cap=p['num_predict']))
    policy = dict(one_repair=True, fresh_job=True, automatic_approval=False, repeat_same_code=True,
        primary_denominator=8, auxiliary='D2 candidate rebound to D1, reconstructed',
        independent=['minimal16.transfer.observe','minimal16.evaluate.previous.scorer().assess'],
        pose='L2 over matched bottom center XYZ, signed gap and Y alignment, or local XYZ displacement',
        missing='no inferred score or improvement, keep in denominator', epsilon_m=1e-6,
        losses='previous true checks no longer true, assumptions reported separately')
    write(WORK/'frozen.json',dict(created=utc(), policy=policy, settings=archive.frozen['settings'],
          model=archive.frozen['arms']['V'], prior=archive.used, files=hashes(WORK,files),
          code=hashes(ROOT,[HERE/k for k in FILES]),order=order))
    once(WORK/'frozen.sha256',sha(WORK/'frozen.json').encode())
    print('frozen',sha(WORK/'frozen.json'),len(order))


def frozen():
    require((WORK/'frozen.sha256').read_text()==sha(WORK/'frozen.json'), 'freeze mismatch')
    data = read(WORK/'frozen.json')
    check(ROOT,data['code'])
    check(OLD,data['prior'])
    check(ROOT,read(OLD/'frozen.json')['sources'])
    check(WORK,data['files'])
    return data


def execute(row, model):
    p = read(WORK/'inputs'/(row['key']+'.json'))
    msg = payload(p,row['arm'])
    require(digest(core.compact(msg).encode())==row['message_sha256'], 'message mismatch')
    data = Archive().result(row['key'])
    raw = (OLD/p['base_path']).read_bytes()
    require(digest(raw)==p['input_sha256']==data['input_sha256'], 'wrong IFC')
    state = ready()
    seed = row['seed']
    model.identity['options'] = dict(core.OPTIONS,seed=seed)
    case = {k:data[k] for k in ('request','revision','selected_ids','conditions','input_sha256')}
    case.update(input_ifc=raw)
    job = prior.Job(case,WORK/'jobs',model,seed,job_id=row['job_id'],library=True,attempts=1)
    job.arm, job.attempt, job.additional_map = 'C', 1, False
    job.measured = job.judgment = job.linked = job.bounded = True
    job.catalog = data['catalog']
    job.result.update(readiness=state, survey=data['survey'], history=[], static=[],
        candidate_only_ids=p['candidate_only_ids'], prior_candidate=p['candidate_sha256'],
        prior_code=p['code_sha256'], input_call=p['old_call'], paired_replay=row)
    try:
        reply = job.ask(model,'repair',p['system'],msg,row['cap'])
        body = read(job.path/'call-1.json')
        require(body['messages']==[dict(role='system',content=p['system']),
                dict(role='user',content=core.compact(msg))] and
                body['options']==dict(core.OPTIONS,seed=seed,num_predict=row['cap']),'model call drift')
        source = core.public_code(reply)
        rec, out, _ = job.screen(source)
        if out is None:
            job.result['status'] = rec['status']
        else:
            view = WORK/'views'/(row['job_id']+'-1')
            once(view/'candidate.ifc',out)
            once(view/'scene.json',vm.read_artifact(rec['runner']['job_id'],'scene.json'))
            rec['measurement'] = prior.physics.measure(raw,out,data['selected_ids'],[],before_probe=job.tick)
            boundary.enforce(case['request'],rec,digest(raw),live=True,selected=data['selected_ids'])
            job.check()
            job.result['status'] = 'measured'
    except core.Stopped as exc:
        job.result.update(status=exc.status,error=str(exc)[:600])
        if exc.status in ('execution_blocked','model_failed'):
            raise
    finally:
        job.result.update(finished_at=utc(),duration_ms=job.elapsed(),lookups=job.lookups,
                          verified_for_approval=False)
        job.persist()
    print(row['key'],row['arm'],job.result['status'],job.elapsed(),flush=True)


def run():
    plan = frozen()
    require(core.DATA==LAB and not (WORK/'sealed.json').exists(), 'wrong or complete run')
    ready(True)
    for row in plan['order']:
        marker = WORK/'finished'/(row['job_id']+'.json')
        if marker.exists():
            check(WORK,read(marker))
            continue
        folder = WORK/'jobs'/row['job_id']
        require(not folder.exists(),'unsealed interrupted job, no automatic retry')
        execute(row,identity())
        files = list(folder.glob('*'))+list((WORK/'views'/(row['job_id']+'-1')).glob('*'))
        write(marker,hashes(WORK,files))
    seal = {}
    for row in plan['order']:
        files = read(WORK/'finished'/(row['job_id']+'.json'))
        check(WORK,files)
        seal.update(files)
    seal['jobs/events.sqlite3'] = sha(WORK/'jobs/events.sqlite3')
    seal['frozen.json'] = sha(WORK/'frozen.json')
    frozen()
    write(WORK/'sealed.json',dict(created=utc(),files=seal))


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action',choices=['freeze','run','score','verify'])
    action = parser.parse_args().action
    if action=='freeze':
        freeze()
    elif action=='run':
        run()
    else:
        from .repair_score import score
        score(verify_only=action=='verify')
