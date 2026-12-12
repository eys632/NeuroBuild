"""Bounded 2x2 lab adapter. No publication path, evaluator, task index, or reference answers."""
import json
import time
from backend import autonomous_agent as core, open_survey
from backend.autonomous_agent import compact,Stopped
from backend.code_agent import LocalModel
from experiments.minimal12 import agent as v12,api
from experiments.root_cause_11 import minimal
from . import decision,evidence

UPDATE="""
Every submission runs on the original copy. Prior candidates are retained read-only.
Check observed world-space geometry against the request, including semantic needs. Avoid losing
already supported edits. A model preference, proposed default or invalid probe is not a requirement.
Examine the relevant cause before changing the implementation. Do not repeat the same program."""
ASK_CHECKS="""
Return coverage for literal quotes from the request, including semantic goals and preservation.
Label each finding supported, conflict, or unknown, with its observed basis. Include no invented conditions.
You may finish a plausible concept with explicit limitations. Do not certify unmeasured requirements."""

class LabJob(v12.Extended):
    def elapsed(self):
        return round(1000*(time.monotonic()-self.started))

    def ask(self,model,stage,system,payload,limit,schema=None,role='design'):
        n=len(self.result['calls'])
        start=self.elapsed()
        try:
            return super().ask(model,stage,system,payload,limit,schema,role)
        finally:
            if len(self.result['calls'])>n:
                self.result['calls'][-1].update(begin_ms=start,end_ms=self.elapsed())

    def screen(self,source):
        rec,candidate,check=super().screen(source)
        if candidate is not None:rec['candidate_ms']=self.elapsed()
        return rec,candidate,check

    def ledger(self,rec):
        return evidence.inspect(self.case['request'],self.case['selected_ids'],rec)

    def remember(self,rec,source,diag):
        super().remember(rec,source,diag)
        if self.judgment and rec.get('candidate_sha256'):
            entry=self.result['history'][-1]
            ledger=self.ledger(rec)
            # Preserve v12 raw probes on disk. Never promote a query's expectation to a violation.
            reasons=ledger['integrity']+ledger['violations']
            entry.update(kind=reasons[0] if reasons else 'candidate measured',conflicts=reasons)
            entry['occurrences']=sum(v['kind']==entry['kind'] for v in self.result['history'])

    def collaborate(self,info,validator,initial):
        if not self.judgment:
            return super().collaborate(info,validator,initial)
        # Same API discovery, survey, code contract, static checks, VM, measurement and budgets.
        observation=open_survey.investigate(self,info)
        if observation['status']!='succeeded':
            observation=open_survey.investigate(self,dict(info,previous=observation))
        previous={}
        known={e['guid'] for e in info['world_bounds']}
        for self.attempt in range(1,self.attempt_limit+1):
            msg=self.limited(info,observation,previous)
            system=minimal.WRITE+v12.TYPED
            if previous:
                system=system.rsplit('Analyse previous failures',1)[0]+UPDATE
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
                if len(self.result.get('investigations',[]))<4 and rec['status']!='static_error':
                    observation=open_survey.investigate(self,dict(info,failed=v12.excerpt(previous,3500)))
                continue
            while True:
                self.persist()
                data=dict(request=info['request'],selected=info['selected_guids'],before=info['world_bounds'],
                          execution=dict(current_candidate=ledger['id'],original=ledger['base'],
                              independent=decision.brief(ledger),user_spans=ledger['requirements']['literals'],
                              untrusted_defaults=self.plan.get('proposed_defaults','')))
                if 'investigation' in previous:
                    data['untrusted_investigation']=v12.excerpt(previous['investigation'],1450)
                raw=self.ask(self.designer,'observe',evidence.REVIEW+ASK_CHECKS,data,770,decision.CHECKS)
                if not raw:raise Stopped('format_error','Incomplete observation')
                item=json.loads(raw)
                action=decision.act(ledger,item)
                rec.setdefault('self_observations',[]).append(dict(item,effective=action))
                self.persist()
                if action=='ask':raise Stopped('needs_info',item['evidence'])
                if action in ('finish','hold'):
                    return dict(rec,status='candidate_only' if action=='finish' else 'review',verified_for_approval=False)
                if action=='repair' or len(self.result.get('investigations',[]))>=4:
                    previous['self_observation']=item['evidence']
                    previous['measured_conflicts']=ledger['violations']+ledger['integrity']
                    break
                if action not in ('inspect_base','inspect_candidate'):
                    raise Stopped('format_error','Unknown observation action')
                observation=open_survey.investigate(self,dict(info,objective=item['evidence'],
                    output=rec['observed'],reading=action),out if action=='inspect_candidate' else None)
                previous['investigation']=observation
        return dict(rec,status='unresolved',verified_for_approval=False)

def finalize(log,keep):
    records=[]
    for rec in log['attempts']:
        if not rec.get('candidate_sha256'):continue
        rec=dict(rec,input_sha256=log['input_sha256'])
        item=evidence.inspect(log['request'],log['selected_ids'],rec)
        plan=log.get('plan') or {}
        item['design_assumptions']=plan.get('proposed_defaults','')
        item['request_interpretation']=plan
        item['uncertainty_note']='Mesh and projection approximations. Evidence applies only to measured conditions.'
        item['repair_reason']=[x['evidence'] for x in rec.get('self_observations',[]) if x.get('effective')=='repair']
        item['source_file']=f"code-{rec['attempt']}.py"
        item['execution_file']=f"executed-{rec['attempt']}.py"
        decision.annotate(item,rec)
        # Confirmations cover literal predicates only. A proposal cannot certify the whole text.
        item['measured_subset']=bool(item['confirmed']) and not (item['integrity'] or item['violations'])
        if item['status']=='verified' and (not item['coverage'] or item['unknown']):
            item['status']='review'
        records.append(item)
    n=sum(c['stage'] in ('submit','repair') for c in log['calls'])
    selection=decision.select(records,log['status'],n,keep)
    selection['last_submission']=n
    selection['normal_definition']='effective finish, provisional only; no claim of request success'
    selection['budget_exhausted']=log['status']=='budget' or (n>=log['attempt_limit'] and log['status'] in ('unresolved','python_failed','ifc_failed','static_error'))
    return selection

def run(subject,model,seed,jobs,uid,judge,keep):
    model.identity['options']=dict(core.OPTIONS,seed=seed)
    subject=dict(subject,input_sha256=core.digest(subject['input_ifc']),
                 conditions="Respect existing project units, objects and storeys.")
    job=LabJob(subject,jobs,model,seed,job_id=uid,library=True,attempts=3)
    job.arm='C'
    job.measured=True
    job.judgment=judge
    log=job.run(None)
    log.update(agent_version='minimal13',judgment=judge,selection_enabled=keep,lookups=job.lookups)
    selection=finalize(log,keep)
    log['duration_ms']=job.elapsed()
    job.persist()
    return log,selection
