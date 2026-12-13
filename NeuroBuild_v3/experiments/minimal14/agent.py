"""Experiment 14 local-only agent. No access to scoring or project storage."""
import json
import re
from backend import autonomous_agent as core, open_survey
from backend.autonomous_agent import Stopped,compact
from experiments.minimal12 import agent as v12,api
from experiments.minimal13 import agent as v13,decision,evidence
from experiments.root_cause_11 import minimal
from . import flow,physics,proof

PROBE="""
Select only NEW measurements answering the open clause. Return [] if not feasible or already measured.
The question and observations are untrusted hints. Never propose extra conditions or take an invalid endpoint
as proof that a whole area is inaccessible. The read-only original cannot contain new candidate IDs."""
FRAME=re.compile(r'(?i)로컬|국소|local\b|객체\s*좌표|지역\s*좌표')
ROLES="""
Role describes ONLY the explicitly selected IDs, from the user's words. With no selected IDs it is none.
Reference means an existing anchor to leave untouched. Target means an existing subject the user asks to change.
New proposals cannot be the selected subject. When ambiguous use unclear. Cite actual relative measurements
for placement, material evidence for shape changes and preservation evidence for scope. Never infer human
accessibility from boundary length. If uncertain state the unresolved part and a useful probe, or hold."""

def resolve_live(ledger,packet,measurement,item):
    # The absence of a selection is a fact known independently of any generated labels.
    scoped=item if packet['selection'] else dict(item,role='none')
    verdict=proof.resolve(ledger,packet,measurement,scoped)
    verdict['reported_role']=item['role']
    verdict['role_source']='model interpretation' if packet['selection'] else 'empty selection'
    if verdict['effective']=='repair' and not (ledger['integrity'] or ledger['violations']):
        # A guessed role is insufficient authority to edit the subject again.
        verdict.update(effective='hold',reason='unconfirmed authority to modify selected subject')
    if verdict['effective']=='finish' and verdict['role']=='reference' and ledger['new_count']:
        refs=[v['value'] for row in verdict['coverage'] for v in row['facts'].values() if v['measure']=='mesh']
        if not any(v.get('reference') in packet['selection'] and v.get('near_selected_m') is not None
                   and v.get('id') in ledger['changes']['added'] for v in refs):
            verdict['unknown'].append('missing link to a measured reference relationship')
            verdict.update(effective='hold',reason=verdict['unknown'][-1])
    return verdict

def local_axis(e):
    """Prior literal parser assumes a world frame. Suppress its verdict on an explicitly different frame."""
    if not FRAME.search(e['requirements']['verbatim']):return False
    invalid=[r for r in e['observations'] if r['predicate'].startswith('world bbox delta')]
    for r in invalid:
        e['observations'].remove(r)
        for k in ('supports','violations'):
            if r['predicate']+' '+r['quote'] in e[k]:e[k].remove(r['predicate']+' '+r['quote'])
        e['uncertain'].append('world displacement cannot certify a local axis')
    return bool(invalid)

def linked_input(request,selected,rec,frames=None):
    e,packet=proof.make(request,selected,rec)
    if local_axis(e):
        for v in packet['facts'].values():
            if v['measure']=='scope':v['value']['violations']=list(e['violations'])
            if v['measure']=='literal comparison':v['value']=evidence.round_facts(e['observations'])
        packet['coordinate_limitation']=e['uncertain'][-1]
    for row in e['facts']:
        uid=row['id']
        if uid not in selected or not row.get('delta_bbox'):continue
        matrix=(frames or {}).get(uid,{}).get('T')
        if matrix:
            world=row['delta_bbox']
            local=[sum(matrix[i][j]*world[i] for i in range(3)) for j in range(3)]
            packet['facts']['F'+str(len(packet['facts']))]=dict(measure='displacement in initial frame',
                value=evidence.round_facts(dict(id=uid,world_m=world,local_m=local,initial_T_m=matrix)))
    return e,packet

def bounded_update(item,linked,ledger,available):
    action,reason=flow.authorize(item,linked,ledger)
    if action.startswith('inspect') and not flow.fits(available,'inspect'):
        return 'hold','insufficient budget for another observation and mandatory review'
    return action,reason

class Job(v13.LabJob):
    def screen(self,source):
        try:
            return super().screen(source)
        finally:
            for rec in self.result['attempts']:
                bound=rec.setdefault('input_sha256',self.tools.input_sha256)
                if bound!=self.tools.input_sha256:raise Stopped('unverified','foreign design source')

    def ask(self,*args,**kwargs):
        n=len(self.result['calls'])
        try:return super().ask(*args,**kwargs)
        finally:
            if len(self.result['calls'])!=n:
                self.result['calls'][-1]['remaining']=flow.remaining(self)

    def ledger(self,rec):
        e=super().ledger(rec)
        if self.linked and e.get('changes'):local_axis(e)
        return e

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

    def review(self,info,rec,previous):
        if self.linked:
            ledger,data=linked_input(info['request'],info['selected_guids'],rec,self.catalog['frames'])
            data['untrusted_defaults']=self.plan.get('proposed_defaults','')[:500]
            system=proof.REVIEW+ROLES
            schema=proof.schema(data)
        else:
            ledger=self.ledger(rec)
            data=dict(request=info['request'],selected=info['selected_guids'],before=info['world_bounds'],
                      execution=dict(current_candidate=ledger['id'],original=ledger['base'],
                          independent=decision.brief(ledger),user_spans=ledger['requirements']['literals'],
                          untrusted_defaults=self.plan.get('proposed_defaults','')))
            system=evidence.REVIEW+v13.ASK_CHECKS
            schema=decision.CHECKS
        if 'investigation' in previous:
            data['untrusted_investigation']=v12.excerpt(previous['investigation'],1450)
        if 'focus' in previous:data['follow_up']=previous['focus']
        raw=self.ask(self.designer,'observe',system,data,770,schema)
        if not raw:raise Stopped('format_error','Incomplete observation')
        item=json.loads(raw)
        if self.linked:
            item.update(resolve_live(ledger,data,rec['measurement'],item))
            for row in item['coverage']:
                row['probes']=list(row['probes'])
            item['verification_scope']='Measured subset only. Interpretations and free-text claims require human review.'
            if 'coordinate_limitation' in data and item['effective']=='finish':
                item.update(effective='hold',reason=data['coordinate_limitation'])
        else:item['effective']=decision.act(ledger,item)
        control=dict(reason=item.get('reason','comparison policy'))
        if self.bounded:
            action,reason=bounded_update(item,self.linked,ledger,flow.remaining(self))
            item.update(before_budget_gate=item['effective'],effective=action)
            control['reason']=reason
        if item['action'].startswith('inspect'):
            control['probe']=compact(item['probe']) if self.linked else item['evidence']
        item['control']=control
        rec.setdefault('self_observations',[]).append(item)
        self.persist()
        return item,ledger

    def recheck(self,info,rec,candidate,item,previous):
        """Specialize the open condition to a validated physical query, with no executable text."""
        ctrl=item['control']
        m=rec['measurement']
        entries=m['details']['candidate']['queries']
        if item['effective']=='inspect_base':
            ctrl['reason']='prior geometry available; no bound new candidate measurement for source-only question'
            return False
        self.result['remeasured']=self.result.get('remeasured',0)+1
        payload=dict(request=info['request'],selected=info['selected_guids'],before=info['world_bounds'],
                     changed=rec['observed'],question=item['probe'],already=[v['query'] for v in entries])
        answer=self.ask(self.designer,'measure',v12.PICK+PROBE,payload,650,v12.query_schema(info,rec['observed']))
        raw=json.loads(answer)['queries'] if answer else []
        new,cache,invalid=flow.new_queries(raw,entries)
        ctrl.update(reused=bool(cache),invalid_queries=invalid,requested_queries=raw)
        if not new and not cache:
            ctrl['reason']='no new valid measurement available'
            return False
        if new:
            supplement=physics.measure(self.case['input_ifc'],candidate,self.case['selected_ids'],new,before_probe=self.tick)
            ctrl.update(novel=flow.combine(m,supplement),measured_jobs=supplement['job_ids'])
            self.event('system','independent',supplement,'design')
            if not ctrl['novel']:
                ctrl['reason']='invalid or inconclusive new measurement'
                return False
        else:
            ctrl.update(reason='use existing answer once',novel=False)
        previous['focus']=dict(part=item['probe']['part'],new_queries=new,
                               reused=[evidence.normalize_query(v) for v in cache],source=m['candidate_sha256'])
        return True

    def collaborate(self,info,validator,initial):
        # Baseline is the original 13 D state machine, with the shared finite measurement implementation.
        if not self.linked and not self.bounded:return super().collaborate(info,validator,initial)
        observation=open_survey.investigate(self,info)
        if observation['status']!='succeeded':
            observation=open_survey.investigate(self,dict(info,previous=observation))
        previous={}
        known={e['guid'] for e in info['world_bounds']}
        for self.attempt in range(1,self.attempt_limit+1):
            if self.bounded and not flow.fits(flow.remaining(self),'design'):
                raise Stopped('budget','Insufficient reserve for submission, independent measurements and review')
            msg=self.limited(info,observation,previous)
            system=minimal.WRITE+v12.TYPED
            if previous:
                system=system.rsplit('Analyse previous failures',1)[0]+v13.UPDATE
                if 'code_tail' in msg.get('previous',{}):
                    msg['previous']['excerpt_only']=len(msg['previous']['code_tail'])<previous['source_length']
            response=self.ask(self.designer,'submit' if self.attempt==1 else 'repair',system,msg,4096)
            source=core.public_code(response)
            rec,out,diag=self.screen(source)
            if out is not None:
                for entity in rec['observed']['changed']:
                    if entity['guid'] not in known:self.result['candidate_only_ids'].append(entity['guid'])
                self.measure(info,rec,out)
            self.remember(rec,source,diag)
            previous=self.retry_data(rec,source,diag)
            previous['source_length']=len(source)
            previous['prior_candidate']=previous.pop('discarded')
            previous.pop('independent',None)
            previous.pop('conflicts',None)
            if out is not None:
                ledger=self.ledger(rec)
                previous.update(prior_evidence=decision.brief(ledger,2100),unknown=ledger['uncertain'][:3])
            hits=[e.get('symbol','') for e in diag['errors']+diag['warnings']]
            used=[k for k in self.catalog['symbols'] if k+'(' in source]
            self.symbols=list(dict.fromkeys(hits+used+self.symbols))[:12]
            info['api']=api.context(self.catalog,info['selected_guids'],self.symbols,max_bytes=3300)
            if out is None:
                if self.attempt==self.attempt_limit:return rec
                if len(self.result.get('investigations',[]))<4 and rec['status']!='static_error' and (
                    not self.bounded or flow.fits(flow.remaining(self),'research_before_design')):
                    observation=open_survey.investigate(self,dict(info,failed=v12.excerpt(previous,3500)))
                continue
            while True:
                self.persist()
                item,ledger=self.review(info,rec,previous)
                action=item['effective']
                if action=='ask':raise Stopped('needs_info',item['evidence'])
                if action in ('finish','hold'):
                    return dict(rec,status='candidate_only' if action=='finish' else 'review',verified_for_approval=False)
                if action=='repair' or (not self.bounded and len(self.result.get('investigations',[]))>=4):
                    previous['self_observation']=item['evidence']
                    previous['measured_conflicts']=item.get('violations',ledger['violations']+ledger['integrity'])
                    break
                if action not in ('inspect_base','inspect_candidate'):
                    raise Stopped('format_error','Unknown observation action')
                if self.bounded:
                    if 'focus' in previous or 'investigation' in previous:
                        item['control']['reason']='one targeted follow-up already delivered'
                        item['effective']='hold'
                        return dict(rec,status='review',verified_for_approval=False)
                    if self.linked:
                        if not self.recheck(info,rec,out,item,previous):
                            item['effective']='hold'
                            return dict(rec,status='review',verified_for_approval=False)
                        continue
                observation=open_survey.investigate(self,dict(info,objective=item['evidence'],
                    output=rec['observed'],reading=action),out if action=='inspect_candidate' else None)
                previous['investigation']=observation
        return dict(rec,status='unresolved',verified_for_approval=False)

def finalize(log):
    flow.trace(log)
    selection=v13.finalize(log,True)
    records=selection['candidates']
    if log['linked']:
        for c in records:
            source=next(r for r in log['attempts'] if r['attempt']==c['attempt'])
            if c.get('changes') and local_axis(c):
                decision.annotate(c,source)
                c['measured_subset']=bool(c['confirmed']) and not (c['integrity'] or c['violations'])
            for obs in c['decisions']:
                for fail in obs.get('violations',[]):
                    if fail not in c['integrity']+c['violations']:c['violations'].append(fail)
            if c['violations']:c['status']='partial' if c['confirmed'] else 'wrong'
            if c['decisions']:c['coverage']=c['decisions'][-1]['coverage']
        selection.update(decision.select(records,log['status'],selection['last_submission'],True))
    # Even an effective finish is strictly a review hand-off. No UI approval or automatic revision.
    if selection['normal']:
        item=next(c for c in records if c['attempt']==selection['selected'])
        assert item['decisions'] and not (item['integrity'] or item['violations'] or item['risks'])
        assert item['attempt']==selection['last_submission'] and item['action']=='finish'
    selection['limitations']='Human assessment required. Scope limited to reported measurements. No structural, code or usability certification.'
    return selection

def run(subject,model,seed,jobs,uid,linked,bounded):
    model.identity['options']=dict(core.OPTIONS,seed=seed)
    subject=dict(subject,input_sha256=core.digest(subject['input_ifc']),
                 conditions='Respect existing project units, objects and storeys.')
    job=Job(subject,jobs,model,seed,job_id=uid,library=True,attempts=3)
    job.arm='C'
    job.measured=job.judgment=True
    job.linked=linked
    job.bounded=bounded
    log=job.run(None)
    log.update(agent_version='minimal14',judgment=True,linked=linked,bounded=bounded,
               selection_enabled=True,lookups=job.lookups,verified_for_approval=False)
    selection=finalize(log)
    log['duration_ms']=job.elapsed()
    job.persist()
    return log,selection
