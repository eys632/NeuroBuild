"""Build private review tables from *both* completed phases, with no live transport."""
from collections import Counter
import csv
import io

from collector09 import Collector
from compat09 import LAB, encode, digest, Problem, shapes
from contract09 import decode_b
from grader09 import verify_grade
from linux09 import _directory, _read, _read_json
from oracle09 import boundaries, sequence
from plan09 import TASKS, documents, keys, traverse
from seal09 import FILE, sha
from session09 import record, ensure
from summary09 import summary, usage, _checks


def plain(value):
    if isinstance(value,(list,dict,tuple)):
        value = encode(value).decode()
    # Model-derived strings in exported CSVs must not become spreadsheet formulas.
    if isinstance(value,str) and value.lstrip().startswith(('=','+','-','@')):
        return "'"+value
    return value


def table(path, rows):
    ensure(rows,'empty table '+path.name)
    out = io.StringIO(newline='')
    writer = csv.DictWriter(out,fieldnames=list(rows[0]))
    writer.writeheader()
    for row in rows:
        ensure(row.keys()==rows[0].keys(),'columns '+path.name)
        writer.writerow({k:plain(v) for k,v in row.items()})
    data = out.getvalue().encode('utf-8-sig')
    if path.exists():
        ensure(_read(path)==data,'refusing to replace '+path.name)
    else:
        from linux09 import _publish
        _publish(path,data)


def read_ledger(frozen):
    records,compiled = {},{}
    with Collector(frozen['id'],frozen['fingerprints'],keys()) as ledger:
        status = ledger.summary()
        ensure(status['remaining']==0,'incomplete collection')
        for b,group in traverse(ledger,frozen['messages']):
            records.update({b['key']+'-'+k:v for k,v in group.items()})
            for item in documents(b,group):
                compiled[item['key']] = item['submitted']
    ensure(len(compiled)==288 and len(records)==396,'ledger size')
    return records,compiled,status


def calls_table(path, records, cost):
    slots = _read_json(path/'collector/checkpoint.json')['data']['slots']
    result = []
    for i,s in enumerate(slots):
        key = s['key']
        rec = records[key]
        group,seed,role = key.split('-')
        result.append(dict(slot=i+1,key=key,group=group,seed=int(seed),role=role,
                           state=s['state'],**cost['requests'][key],
                           status=rec.get('status'),error=rec.get('error'),reason=rec.get('done_reason'),
                           sent_utc=s.get('utc') if s['state']!='skipped' else None,
                           finished_utc=rec.get('utc'),request_sha=s.get('request'),
                           receipt_sha=s.get('receipt'),thinking=rec.get('thinking_present'),
                           api_ns=rec.get('total_duration'),generation_ns=rec.get('eval_duration'),
                           prefill_ns=rec.get('prompt_eval_duration'),load_ns=rec.get('load_duration')))
    return result


def checked_phase(path, cost):
    s = _read_json(path/'summary.json')
    ensure(_read_json(path/'usage.json')==cost,'calls')
    ensure(s['aggregate']==summary(s['rows']),'aggregate mismatch')
    stable = [{k:v for k,v in row.items() if not k.endswith('_seconds')} for row in s['rows']]
    ensure(digest(encode(stable))==s['stable'],'summary integrity')
    return s


def indexed(path,kind):
    idx = path/(kind+'-index.json')
    if not idx.exists():
        return None,None
    pointer = _read_json(idx)
    root = path/pointer['folder']
    ensure(root.resolve(strict=True)==root and root.parent==path,'index path')
    f = root/('result.json' if kind=='design' else 'diagnostic.json')
    ensure(sha(f)==pointer['hash'],'changed result')
    return root,_read_json(f)


def proof(path,row,compiled):
    folder = path/row['key']
    ensure(_read_json(folder/'verdict.json')==row,'verdict integrity')
    ensure(_read(folder/'compiled.json')==encode(compiled),'compiled submission')
    design,grade = indexed(folder,'design')
    _,diag = indexed(folder,'diagnostic')
    ensure(bool(grade)==bool(compiled['doc']),'design coverage')
    ensure(bool(diag)==(row['arm'] in 'BC' and bool(compiled.get('rows') and compiled.get('trees'))),
           'diagnostic coverage')
    if grade:
        ensure(grade==verify_grade(design) and grade['stable']==row['proof'],'physical proof')
        ensure(grade['success']==row['success'] and grade['stage']==row['stage'],'grade')
    if diag:
        ensure(not diag['environment'] and diag['stable']==row['diagnostic_proof'],'diagnostic')
    return design,grade or {},diag or {}


def command_issue(row,info,records):
    problems = row['errors']
    if 'R' in problems and problems['R']=='definition':
        try:
            decode_b(records[row['r_key']]['text'],TASKS[row['case']])
        except Problem as error:
            return str(error)
    if 'G' in problems and records[row['g_key']]['stage']=='ok':
        try:
            shapes.compile_g('G2',records[row['g_key']]['text'],TASKS[row['case']],info['dims'],{})
        except Problem as error:
            return str(error)[:240]
    return ''


def classify(row,detail):
    """Earliest observable failure, never a claim about the model's mental state."""
    stage = row['stage']
    if row['success']:
        return '통과'
    if stage in ('truncated','transport','uncertain'):
        return {'truncated':'출력 한도','transport':'통신·응답 처리','uncertain':'전송·수신 미확정'}[stage]
    if stage=='definition':
        if 'unsafe reference' in detail or 'reference length' in detail:
            return '명사·표현 제약'
        return '치수 정의 형식'
    errors = row['errors']
    if 'R' in errors:
        return '관계식 작성'
    if 'G' in errors:
        return '형상 명령 작성'
    if 'join' in errors:
        return '관계식·형상 결합'
    return {'guard':'유효 입력 오거부','invalid':'무효 입력 처리','initial':'최초 실측 불일치',
            'edit':'편집 실측 불일치','cad':'유효 입체 생성 실패','range':'수치 한도'}.get(stage,'미확정')


def probes(diag,dim):
    states = diag.get('states',{})
    minus,plus = [states.get(dim+'_'+suffix,{}) for suffix in ('minus','plus')]
    effects = [r.get('effect','unreached') for r in (minus,plus)]
    effect = ('changed' if 'changed' in effects else 'unchanged' if effects==['unchanged']*2
              else 'unreached' if not diag else 'uninterpretable')
    return dict(minus=effects[0],plus=effects[1],effect=effect,
                minus_status=minus.get('status'),plus_status=plus.get('status'))


def collect_states(row,result):
    case = row['case']
    for step,parent,delta in sequence(case,TASKS[case]['inputs']):
        yield step,parent,delta,False,result.get('steps',{}).get(step,{})
    i = 0
    for near,parent,k,_,invalid in boundaries(case):
        for value in invalid:
            arr = result.get('invalid',[])
            yield 'invalid'+str(i),parent,{k:value},True,arr[i] if arr else {}
            i += 1


def observation(path,state):
    if not state.get('observer'):
        return []
    return _read_json(path/'work'/state['observer']/'observation.json')['metrics']


def aggregate_tables(aggregate,cost):
    arms,changes,types,against = [],[],[],[]
    for pool in ('new','old'):
        group = aggregate[pool]
        for arm,r in group['arms'].items():
            u = cost[pool]['arms'][arm]
            arms.append(dict(cohort=pool,arm=arm,individual=r['individual'],n_individual=36,
                             paired=r['paired'],n_paired=18,types=r['types'],all_seeds=r['all_seeds'],
                             n_types=6,**r['checks'],calls=u['calls'],input_tokens=u['prompt'],
                             output_tokens=u['output'],seconds=u['seconds'],cad_seconds=r['cad_seconds'],
                             diagnostic_seconds=r['diagnostic_seconds']))
            types.extend(dict(cohort=pool,group=k,arm=arm,seeds_passed=v,out_of=3)
                         for k,v in r['seeds_passed'].items())
        for arrow,detail in group['changes'].items():
            for metric,contrast in detail.items():
                changes.append(dict(cohort=pool,comparison=arrow,metric=metric,**contrast))
        for arm,detail in group['against_D'].items():
            for metric,stats in detail.items():
                against.append(dict(cohort=pool,arm=arm,metric=metric,**stats))
    return dict(performance=arms,changes=changes,families=types,against_D=against)


def run():
    f = _read_json(FILE)
    ensure(sha(FILE)==FILE.with_suffix('.sha256').read_text().strip(),'preparation drift')
    root = LAB/'runs'/f['id']
    dest = _directory(LAB/'review')
    records,compiled,status = read_ledger(f)
    cost = usage(records)
    data,replay = [checked_phase(root/phase,cost) for phase in ('primary','replay')]
    ensure(data['stable']==replay['stable'],'replay mismatch')
    tables = aggregate_tables(data['aggregate'],cost)
    tables['requests'] = calls_table(root,records,cost)
    metrics,edits,decisions,dimensions,comparisons = [],[],[],[],[]
    categories = Counter()
    for row,repeat in zip(data['rows'],replay['rows'],strict=True):
        key = row['key']
        info = compiled[key]
        here = {k:row[k] for k in ('key','cohort','group','case','seed','arm','side')}
        path,result,diag = proof(root/'primary',row,info)
        retry,again,other = proof(root/'replay',repeat,info)
        ensure(row['key']==repeat['key'],'row order')
        detail = command_issue(row,info,records)
        category = classify(row,detail)
        categories[row['cohort'],row['arm'],category]+=1
        decisions.append(dict(**here,success=row['success'],stage=row['stage'],observed=category,
                              first=result.get('first'),reason=result.get('reason') or detail,
                              R=row['r_key'],G=row['g_key'],errors=row['errors'],use=row['use'],
                              defined=info['dims'],compiled=bool(info['doc']),
                              cad=result.get('cad'),initial=result.get('initial'),valid=result.get('valid'),
                              **_checks(row),cad_seconds=row['cad_seconds'],diagnostic_seconds=row['diagnostic_seconds']))
        for dim,meaning in info['dims'].items():
            dimensions.append(dict(**here,dim=dim,meaning=meaning,use=row['use'].get(dim,'unreached'),
                                   success=row['success'],**probes(diag,dim)))
        pairs = zip(collect_states(row,result),collect_states(repeat,again),strict=True)
        n = 0
        for (step,parent,change,invalid,s),(_,_,_,_,t) in pairs:
            ms = observation(path,s)
            ensure(ms==observation(retry,t),'readback mismatch '+key+' '+step)
            n+=len(ms)
            edits.append(dict(**here,step=step,parent=parent,edit=change,invalid=invalid,
                              status=s.get('status','unreached'),preserved=s.get('preserved'),
                              ok=s.get('correct' if invalid else 'ok'),reason=s.get('reason'),
                              verdict=s.get('verdict'),guard_flips=s.get('flips'),
                              flags=s.get('flags'),readback=bool(ms),differences=sum(not m['ok'] for m in ms)))
            for i,m in enumerate(ms):
                metrics.append(dict(key=key,step=step,invalid=invalid,position=i+1,
                                    **{k:m.get(k) for k in ('label','actual','target','unit','tolerance','ok')}))
        ensure(n==row['counts'].get('metrics',0),'readback count')
        comparisons.append(dict(key=key,primary=row['stage'],replay=repeat['stage'],
                                primary_pass=row['success'],replay_pass=repeat['success'],
                                design=result.get('stable'),replay_design=again.get('stable'),
                                diagnostic=diag.get('stable'),replay_diagnostic=other.get('stable'),
                                metrics_equal=n,cad_s=repeat['cad_seconds'],diagnostic_s=repeat['diagnostic_seconds']))
    tables.update(verdicts=decisions,dimensions=dimensions,edits=edits,measurements=metrics,replay=comparisons,
                  failure_stages=[dict(cohort=c,arm=a,category=k,n=v) for (c,a,k),v in sorted(categories.items())])
    for label,rows in tables.items():
        table(dest/(label+'.csv'),rows)
    result = dict(collection=status,stable=data['stable'],rows={k:len(v) for k,v in tables.items()},
                  primary=data['aggregate']['primary'],verified_static_D=f['messages']['d_matches'])
    record(dest/'audit.json',result)
    print(result['rows'],result['primary'],data['stable'])


if __name__=='__main__':
    run()
