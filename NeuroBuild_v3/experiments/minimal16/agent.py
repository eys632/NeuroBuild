"""Same bounded designer and sandbox. Evidence is joined by identity, not by raw citation affinity."""
import json
from .protocol import core,write,digest
from . import verifier,intent,measure as physics
from .forensic import classify15
from backend.autonomous_agent import Stopped,compact
from experiments.minimal15 import agent as baseline
from experiments.minimal14 import agent as earlier,flow,proof
from experiments.minimal12 import agent as v12,api
from experiments.root_cause_11 import minimal


def packet(scope,data,result):
    data['parts']={k:p['text'] for k,p in scope['clauses'].items()}
    facts=data['facts']
    extra=[dict(measure='original fields changed (deny others)',value=result['rights']['observed'])]
    for c in result['checks']:
        v,r=c['observed'],c['requirement']
        q=next((k for k,p in scope['clauses'].items() if p['span']==r['span']),None)
        projection={k:v.get(k) for k in ('observed_id','reference','axis','frame','unit','value','not_exercised')
                    if v.get(k) is not None}
        if v.get('clear_strip'):projection['clear_strip']=v['clear_strip']
        extra.append(dict(measure=r['metric'],clause=q,value=projection))
    for item in extra:
        if len(compact(data).encode())+len(compact(item).encode())>13000:break
        facts['F'+str(len(facts))]=item
    return data


def control(raw,scope,data,verdict):
    """A reviewer's public assessment can veto delivery, never substitute for evidence."""
    original=scope['base'];candidate=verdict['candidate']
    assert original==data['source']==verdict['base'] and candidate==data['candidate']
    coverage=[];unknown=list(verdict['warnings'])
    statements=raw.get('checks',[])
    if not statements or any(x.get('part') not in data['parts'] or not x.get('refs') or
        not all(f in data['facts'] for f in x['refs']) for x in statements):
        unknown.append('invalid review references')
    for k,p in scope['clauses'].items():
        matches=[r for r in verdict['checks'] if r['requirement']['span']==p['span']]
        assertions=[r for r in statements if r.get('part')==k]
        ids=[r['observed']['measurement_id'] for r in matches]
        findings={r.get('finding') for r in assertions}
        if findings!={'supported'}:unknown.append('unconfirmed reviewer assessment '+k)
        if not matches:
            unknown.append('no independently linked condition '+k)
        states={r['state'] for r in matches}
        coverage.append(dict(part=k,quote=p['text'],category='explicit',finding='conflict' if 'conflict' in states
             else 'supported' if states=={'supported'} else 'unknown',source=original,candidate=candidate,
             facts=ids,model_references=assertions,units=data['units'],probes=verdict['probes'],
             basis='computed from independently bound operands'))
    if not raw.get('evidence','').strip():unknown.append('missing review summary')
    authorized='target' if scope['permissions'] else 'reference' if scope['selection'] else 'none'
    if raw['role']!=authorized:unknown.append('unresolved reviewer role')
    hard=verdict['violations']
    if hard:action,reason='repair','confirmed violation'
    elif raw['action']=='finish' and verdict['passed'] and not unknown:
        action,reason='finish','model finish and complete bound checks'
    elif raw['action']=='inspect_candidate' and not scope['warnings'] and any(
         r['state']=='unknown' and r['requirement']['metric']=='free_space' for r in verdict['checks']):
        action,reason=raw['action'],'new probe may reduce unresolved access scope'
    else:action,reason='hold','review or independent evidence incomplete'
    return dict(verdict,effective=action,reason=reason,coverage=coverage,warnings=unknown,
                model_action=raw['action'],model_role=raw['role'],authorized_role=authorized)


class Job(baseline.Job):
    def discover(self):
        def ask(*args):return self.ask(self.designer,*args)
        first=intent.enter(ask,self.case,self.parent)
        self.result.update(entry=first,intent_before=first)
        write(self.path/'entry.json',first)
        self.persist()
        if first['choice']=='wait':
            self.result['question']=first['question']
            raise Stopped('needs_info',first['question'])
        info=minimal.Minimal.discover(self)
        self.result.update(history=[],static=[],candidate_only_ids=[])
        self.tick()
        self.catalog=api.catalog(self.case['input_ifc'])
        self.result['catalog']=self.catalog
        scope=intent.refine(ask,first,info,self.catalog)
        if not intent.valid(scope,self.case['request'],self.case['selected_ids'],self.tools.input_sha256):
            raise Stopped('unverified','scope mismatch')
        write(self.path/'intent.json',scope)
        self.result['intent']=scope
        self.plan=scope['plan']
        self.symbols=[k for k in self.plan['symbols'] if k in self.catalog['symbols']][:10]
        self.result['plan']=self.plan
        self.event('design','api_query',self.plan)
        self.persist()
        info.update(original_hash=self.tools.input_sha256,plan=self.plan,
                    api=api.context(self.catalog,self.case['selected_ids'],self.symbols,max_bytes=3300))
        return info

    def review(self,info,rec,previous):
        scope=self.result['intent']
        ledger,data,verdict=verifier.assess(scope,rec)
        packet(scope,data,verdict)
        data['untrusted_defaults']=self.plan.get('proposed_defaults','')[:500]
        schema=proof.schema(data)
        schema['properties']['checks']['maxItems']=min(24,max(8,len(data['parts'])))
        if 'focus' in previous:data['follow_up']=previous['focus']
        raw=self.ask(self.designer,'observe',proof.REVIEW+earlier.ROLES,data,770,schema)
        if not raw:raise Stopped('format_error','Incomplete observation')
        item=json.loads(raw)
        result=control(item,scope,data,verdict)
        item.update(binding=result,unknown=result['warnings'],reported_role=item['role'],
                    role_source='original permissions',verification_scope='Only independent, bound observations',
                    **{k:result[k] for k in ('effective','reason','coverage','violations')})
        action,reason=earlier.bounded_update(item,True,ledger,flow.remaining(self))
        item.update(before_budget_gate=item['effective'],effective=action,control=dict(reason=reason))
        if item['action'].startswith('inspect'):item['control']['probe']=compact(item['probe'])
        rec.setdefault('self_observations',[]).append(item)
        self.persist()
        return item,ledger

    def measure(self,info,rec,candidate):
        proposed=[]
        assertions=[]
        optional=(flow.fits(flow.remaining(self),'optional') if self.bounded
                  else len(self.result['calls'])+2<=core.LIMITS['model_calls'])
        if optional:
            raw=self.ask(self.designer,'measure',v12.PICK+" For assertions, include only properties directly needed by the request. Give a verbatim quote for each. Use [] when uncertain. Selection means the user's selected object.",dict(request=info['request'],
                selected=info['selected_guids'],before=info['world_bounds'],changed=rec['observed']),
                650,v12.query_schema(info,rec['observed']))
            if raw:
                parsed=json.loads(raw)
                proposed=parsed['queries']
                if isinstance(parsed['assertions'],list):assertions=parsed['assertions']
        if not isinstance(proposed,list) or len(proposed)>4:proposed=[]
        m=physics.measure(self.case['input_ifc'],candidate,self.case['selected_ids'],proposed,before_probe=self.tick)
        if m['input_sha256']!=self.tools.input_sha256 or m['candidate_sha256']!=rec['candidate_sha256']:
            raise Stopped('unverified','Unbound IFC measurement')
        v12.check_assertions(info['request'],info['selected_guids'],assertions,m)
        rec.update(model_hypotheses=assertions,measurement=m,requested_measurements=proposed)
        self.event('system','independent',m,'design')
        self.persist()


def run(subject,model,seed,jobs,uid,additional_map=False,parent=None):
    model.identity['options']=dict(core.OPTIONS,seed=seed)
    subject=dict(subject,input_sha256=core.digest(subject['input_ifc']),
                 conditions='Respect existing project units, objects and storeys.')
    job=Job(subject,jobs,model,seed,job_id=uid,library=True,attempts=3)
    job.arm='C'  # inherited experimental API and measurement path, never sent as a label
    job.measured=job.judgment=job.linked=job.bounded=True
    job.additional_map=additional_map
    job.parent=parent
    log=job.run(None)
    log.update(agent_version='minimal16',judgment=True,linked=True,bounded=True,
               selection_enabled=True,lookups=job.lookups,verified_for_approval=False)
    selection=earlier.finalize(log)
    if selection['normal']:
        final=selection['candidates'][-1]['decisions'][-1]
        witness=final['binding']
        assert final['action']=='finish' and witness['effective']=='finish'
        assert not witness['warnings'] and not witness['violations']
        assert witness['candidate']==selection['candidate_id']
        selection['presentation']=witness['explanation']
    log['duration_ms']=job.elapsed()
    job.persist()
    return log,selection

def classification(arm,log):
    return (classify15 if arm=='B' else intent.classify)({k:log.get(k) for k in ('entry','intent')})

def run_policy(arm,subject,model,seed,jobs,uid,parent=None):
    assert arm in ('B','V')
    log,selection=(baseline.run if arm=='B' else run)(subject,model,seed,jobs,uid,False,parent)
    log['reachability']=classification(arm,log)
    if selection['normal']:assert not log['reachability']['blocked']
    core.save(jobs/uid/'result.json',log)
    return log,selection
