"""Historical evidence only. Compare supplied hashes, message payloads and precomputed judgments."""
from collections import Counter
from .protocol import *
from experiments.minimal15.aggregate import export

OUT=LAB/'history'
def table(name,rows):
    write(OUT/(name+'.json'),rows)
    raw=export(rows)
    if isinstance(raw,str):raw=raw.encode('utf8')
    path=OUT/(name+'.csv')
    if path.exists():assert path.read_bytes()==raw
    else:path.write_bytes(raw)

def run():
    old=read(OLD/'frozen.json')
    seal=read(OLD/'sealed.json')
    sha=lambda p:digest(p.read_bytes())
    assert seal['freeze']==sha(OLD/'frozen.json')
    assert sha(OLD/'viewer/index.html')==read(OLD/'viewer/check.json')['index_sha256']==sha(OLD/'review/index.html')
    assert all(sha(OLD/k)==v for k,v in {**seal['jobs'],**seal['artifacts']}.items())
    j={r['key']:r for r in read(OLD/'summary/jobs.json')}
    a={(r['key'],r['attempt']):r for r in read(OLD/'summary/attempts.json')}
    pairs=[];steps=[];bad=[];errors=[];transitions=[]
    assert len(j)==70
    for i in range(0,70,2):
        specs=old['order'][i:i+2]
        logs={x['arm']:read(OLD/'jobs'/x['job_id']/'result.json')for x in specs}
        assert all(logs['V'][k]==logs['W'][k]for k in ('input_sha256','request','selected_ids','revision','seed'))
        p=dict(case=specs[0]['case'],seed=specs[0]['seed'],request=logs['V']['request'],
               selection=logs['V']['selected_ids'],original=logs['V']['input_sha256'])
        for x in specs:
            k=x['key'];arm=x['arm'];job=logs[arm];path=OLD/'jobs'/x['job_id']
            sel=read(path/'selection.json')
            assert job['input_sha256']==p['original'] and j[k]['normal']==sel['normal']
            attempts={v['attempt']:v for v in job['attempts']}
            p[arm]=dict(**{f:j[k][f] for f in ('first_met','first_valid_met','ever_met','selected_met','normal_met','selected_withheld','blocked_in_advance')},
                   chosen=sel['candidate_id'],status=job['status'],mesh=(a[k,sel['selected']]['mesh_hash']if sel['selected'] else None))
            intent=job.get('intent') or {}
            for n,call in enumerate(job['calls'],1):
                if call['stage']not in ('submit','repair'):continue
                msg=read(path/f'call-{n}.json')['messages'][1]['content']
                payload=json.loads(msg)
                assert payload['request']==p['request'] and payload['selected_guids']==p['selection']
                attempt=call['attempt'];rec=attempts.get(attempt,{})
                if x['subset']=='unseen'and attempt==1:
                    errors.append(dict(key=k,original=p['request'],raw=intent.get('proposal'),accepted=intent.get('operations'),
                        formal=intent.get('requirements'),warnings=intent.get('warnings'),before=job['reachability'],
                        received=payload.get('plan'),has_compiled_requirements='requirements'in payload,
                        sent_keys=list(payload),request_msg=sha(path/f'call-{n}.json'),design_count=len(attempts),error=job.get('error')))
                if attempt==1:continue
                prev=attempts.get(attempt-1,{})
                oldrow=a.get((k,attempt-1),{})
                last=(prev.get('self_observations')or[{}])[-1]
                inputs=payload.get('previous',{})
                observed=inputs.get('prior_evidence') or {}
                wire=core.compact(inputs)
                try:code_hash=digest(core.public_code(call['public_response']).encode())
                except core.Stopped:code_hash=None
                if rec:assert code_hash==rec['code_sha256']
                outcome=rec.get('status',job['status'])
                tab=a.get((k,attempt),{})
                oldhash=oldrow.get('ifc')
                rows=last.get('binding',{}).get('checks',[])
                before=prev.get('measurement',{}).get('details',{}).get('delta',{})
                after=rec.get('measurement',{}).get('details',{}).get('delta',{})
                transitions.append(dict(key=k,arm=arm,attempt=attempt,prior_status=prev.get('status'),
                  prior_grade=oldrow.get('outcome'),prior_ifc=oldhash,action=last.get('action'),control=last.get('effective'),
                  prior_error=prev.get('error'),prior_code=prev.get('code_sha256'),code=code_hash,
                  identical_code=any(code_hash==c.get('code_sha256')for m,c in attempts.items()if m<attempt),
                  sent_hash=digest(msg.encode()),body=f'jobs/{x["job_id"]}/call-{n}.json',keys=list(inputs),
                  excerpt=inputs.get('excerpt_only'),code_length=inputs.get('source_length'),
                  tail_length=len(inputs.get('code_tail','')),sent=inputs,omissions=observed.get('omitted',[]),
                  conflict_signals=[dict(metric=z['requirement']['metric'],value=z['observed']['value'],
                    measurement=z['observed']['measurement_id'],exact_id_in_message=z['observed']['measurement_id'] in wire,
                    value_literal_in_message=core.compact(z['observed']['value'])in wire)for z in rows if z['state']!='supported'],
                  outcome=outcome,grade=tab.get('outcome'),candidate=tab.get('ifc'),
                  same_ifc=(oldhash==tab['ifc'] if oldhash and tab.get('ifc')else None),
                  same_mesh=(oldrow['mesh_hash']==tab['mesh_hash'] if oldrow.get('mesh_hash')and tab.get('mesh_hash')else None),
                  before=before.get('changes'),after=after.get('changes')))
            if arm=='W':
                for m,rec in attempts.items():
                    row=a[k,m]
                    if row.get('ifc') and row['outcome'] in ('failed','partial'):
                        reviews=rec.get('self_observations',[])
                        bad.append(dict(key=k,attempt=m,ifc=row['ifc'],outcome=row['outcome'],unmet=row['unmet'],
                           proposed=any(r['action']=='finish'for r in reviews),status=job['status'],
                           reviews=[dict(action=r['action'],effective=r['effective'],warnings=r['binding']['warnings'],
                                violations=r['binding']['violations'],checks=r['binding']['checks'])for r in reviews]))
        p.update(same_selected=p['V']['chosen']==p['W']['chosen'] if p['V']['chosen'] and p['W']['chosen']else None)
        pairs.append(p)
    assert len(pairs)==35
    group={}
    for tag in ['regression','unseen','all']:
        for arm in 'VW':
            part=[r for r in j.values()if r['arm']==arm and (tag=='all'or(tag=='unseen')==(r['subset']=='unseen'))]
            group[tag+'/'+arm]={z:sum(r[z]for r in part)for z in ('first_met','ever_met','selected_met','normal_met')}
    timeline=[x for x in transitions if x['arm']=='W']
    status=Counter(x['outcome']for x in timeline)
    talk=read(OLD/'dialogue/summary.json')['rows']
    speech=[]
    for r in talk:
        if r['arm']!='W':continue
        # Explicitly trace support, not merely the absence of a pending slot.
        z=r['key']
        reason=('reserved' if r['reserved']else 'delegated'if z in ('L8','L9','L10','L12','Z4')
              else 'explicit permission' if z=='L13' else 'fixed in original / selected or explicitly protected')
        category=('valid wait'if r['matched'] else 'correct slot, form gate' if z in ('T5','L6','Z1','Z3')
                 else 'wrong question' if r['reserved'] else 'unnecessary returned question' if r['question']
                 else 'proceed' if r['status']=='inspect_original' else 'format rejection')
        speech.append(dict(**{s:r[s]for s in ('key','request','decision','detected','status','raw','raw_question','error','question','reserved')},
                           category=category,source=reason))
    summary=dict(matched=group,follow_count=len(timeline),distinct=len({r['key']for r in timeline}),status=dict(status),
        duplicate_bytecode=sum(t['identical_code']for t in timeline),excerpt=sum(bool(r['excerpt'])for r in timeline),
        same_ifc=Counter(str(t['same_ifc'])for t in timeline),same_mesh=Counter(str(t['same_mesh'])for t in timeline),
        bad=len(bad),finish=sum(r['proposed']for r in bad),withheld=[k for k,v in j.items()if v['arm']=='W' and v['selected_withheld']],
        recovered={k:v['first_valid_met']for k,v in j.items() if not v['first_met']and v['ever_met']},
        detected_matches=sum(r['detected']==r['decision']for r in speech),questions=Counter(r['category']for r in speech))
    for name,rows in [('pairs',pairs),('transitions',transitions),('failed',bad),('transfer',errors),('dialogue',speech)]:table(name,rows)
    write(OUT/'summary.json',summary)
    print(summary)
if __name__=='__main__':run()
