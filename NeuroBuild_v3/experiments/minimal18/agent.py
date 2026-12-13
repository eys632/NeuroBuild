"""Single-agent G/T trial. Only T receives the spatial library. No attached evaluation data."""
import json,time,shutil,uuid
from contextlib import nullcontext
from .protocol import LAB,core,ready,read,write,digest,fingerprint,utc
from . import intent,space,bridge
from backend import open_survey
from backend.autonomous_agent import Stopped,compact
from experiments.root_cause_11 import minimal
from experiments.minimal12 import agent as v12,api
from experiments.minimal13 import agent as v13
from experiments.minimal14 import agent as earlier,proof,flow
from experiments.minimal16 import invariants
from experiments.minimal17 import agent as prior,verifier

GUIDE="""
Read contract rows against the verbatim request. Preserve original identities and all protected fields.
Do not use selection order as permission. 'fresh' IDs are placeholders, never GUIDs. Match the same
entity throughout. Use compatible IFC classes; if a use is specified, record the requested noun in
ObjectType where appropriate. Name alone is insufficient. Box origin is min corner; disk origin is center.
Evidence is SI. Prior observed is not the target. A correction = target minus measured on that candidate,
never an extra offset on the original. Reproduce supported operations exactly; change only failing DOFs.
"""
CITE="""
For Qn cite its labeled Fn. Inspect the actual and requested fields, identity and changes yourself.
For every part report finding. Cite only listed facts. Do not claim a broader success.
"""

def size(x):return len(compact(x).encode())

def packet(scope,data,v):
    original=data.pop('facts')
    data['parts']={k:p['text'] for k,p in scope['clauses'].items()}
    facts=data['facts']={}
    data.update(authorized=scope['permissions'],changes=v['rights']['observed'],roles=v['roles'],
                unresolved=v['warnings'],conflicts=v['violations'],assignment=v['rights'].get('binding'),
                columns='entity metric axis frame anchor reference requested actual state detail')
    for key in data['parts']:
        rows=[]
        for c in v['checks']:
            r=c['requirement'];o=c['observed']
            if key in r.get('links',[]):
                rows.append([o.get('protected_id') or o['observed_id'],r['metric'],r['axis'],r['frame'],r.get('point'),
                    o.get('reference'),r['expected'],o['value'],c['state'],o.get('detail') or o.get('clear_strip')])
        facts['F'+str(len(facts))]=dict(clause=key,measure='bound',value=rows)
    data['omitted_facts']=[]
    for key,item in original.items():
        if item['measure'] in ('scope','element','mesh','combined footprint and sections','requested probe') and size(data)+size(item)<10700:
            facts['F'+str(len(facts))]=item
        else:data['omitted_facts'].append(key+' '+item['measure'])
    return data


def measured(v):
    out=dict(base=v['base'],candidate=v['candidate'],
        columns='condition target_ID ref metric axis actual target add_to_replay point frame',
        fix=[],keep=[],unknown=[],conflicts=v['violations'],typed=v['roles'])
    for c in v['checks']:
        r,o=c['requirement'],c['observed']
        key=r['condition']
        if c['state']=='supported':out['keep'].append(key)
        elif c['state']=='unknown':out['unknown'].append(key)
        else:out['fix'].append([key,o['observed_id'],o['reference'],o['metric'],o['axis'],
            o['value'],r['expected'],o.get('correction'),o.get('point'),o.get('frame')])
    return out


def design_packet(info,scope,obs,prev):
    data=dict(info,contract=intent.summary(scope),untrusted_observation=obs,previous=prev)
    raw=fingerprint(data)
    omitted=[]
    # A single payload limit reserves the larger tool documentation for both branches.
    data=json.loads(compact(data))
    def omit(parent,key,path):
        if key in parent:
            removed=parent.pop(key)
            omitted.append(dict(field=path,bytes=size(removed),sha=fingerprint(removed)))
    for k in ('examples','other_installed'):
        if size(data)>8200:omit(data['api'],k,'api.'+k)
    if size(data)>8200:omit(data,'untrusted_observation','untrusted_observation')
    for key in ('history','warnings','verification'):
        if size(data)>8200:omit(data['previous'],key,'previous.'+key)
    if size(data)>8200:omit(data,'plan','plan')
    if size(data)>8200:omit(data['api'],'api','api.api')
    if size(data)>8200 and 'code' in prev:
        lines=prev['code'].splitlines(True)
        if len(lines)>400:lines=lines[-400:]
        while lines and size(data)>8200:
            lines.pop(0)
            data['previous']['code']=''.join(lines)
        omitted.append(dict(field='previous.code head',bytes=size(prev['code'])-size(data['previous']['code'])))
        data['previous']['excerpt_only']=True
    return data,dict(all_sha=raw,sent_sha=fingerprint(data),sent_bytes=size(data),omitted=omitted,
        contract_omitted=data['contract']['omissions'],original_verbatim=data['request']==scope['request'])


class Job(prior.Job):
    def discover(self):
        if hasattr(self,'shared_info'):return self.shared_info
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
        if not intent.valid(scope,self.case['request'],self.case['selected_ids'],self.tools.input_sha256):
            raise ValueError('stale permission envelope')
        invariants.validate(rec['measurement'],source=self.tools.input_sha256,candidate=rec['candidate_sha256'],
                            selected=self.case['selected_ids'],live=True)
        rec.setdefault('evidence_binding',verifier.receipt(scope,rec))
        ledger,data,verdict=verifier.assess(scope,rec)
        packet(scope,data,verdict)
        data['untrusted_defaults']=self.plan.get('proposed_defaults','')[:500]
        schema=proof.schema(data)
        schema['properties']['checks']['maxItems']=min(24,max(8,len(data['parts'])))
        if 'focus' in previous:data['follow_up']=previous['focus']
        raw=self.ask(self.designer,'observe',proof.REVIEW+earlier.ROLES+CITE,data,770,schema)
        if not raw:raise Stopped('format_error','Incomplete observation')
        item=json.loads(raw)
        result=prior.control(item,scope,data,verdict)
        item.update(binding=result,unknown=result['warnings'],reported_role=item['role'],
                    role_source='original permissions',verification_scope='Only independent, bound observations',
                    **{k:result[k] for k in ('effective','reason','coverage','violations')})
        action,reason=earlier.bounded_update(item,True,ledger,flow.remaining(self))
        item.update(before_budget_gate=item['effective'],effective=action,control=dict(reason=reason))
        if item['action'].startswith('inspect'):item['control']['probe']=compact(item['probe'])
        rec.setdefault('self_observations',[]).append(item)
        self.persist()
        return item,ledger

    def collaborate(self,info,validator,initial):
        previous={}
        known={x['guid'] for x in info['world_bounds']}
        state=self.result
        observed=self.shared_observation
        initial_scope=state['intent']
        for self.attempt in range(1,self.attempt_limit+1):
            if not flow.fits(flow.remaining(self),'design'):
                raise Stopped('budget','Insufficient reserve for another candidate and review')
            if not intent.valid(initial_scope,self.case['request'],self.case['selected_ids'],self.tools.input_sha256):
                raise Stopped('unverified','stale design grants')
            msg,trace=design_packet(info,initial_scope,observed,previous)
            trace.update(attempt=self.attempt,call=len(state['calls'])+1)
            state.setdefault('delivery',[]).append(trace)
            system=minimal.WRITE+v12.TYPED+GUIDE+(v13.UPDATE if previous else '')
            # Reserve identical maximum completion space for both designers.
            ceiling=core.OPTIONS['num_ctx']-256-size(msg)-len((system+space.HELP).encode())
            if self.spatial:system+=space.HELP
            trace.update(system_sha=digest(system.encode()),ceiling=ceiling)
            response=self.ask(self.designer,'repair' if previous else 'submit',system,msg,min(4096,ceiling))
            source=core.public_code(response)
            trace['code_sha256']=digest(source.encode())
            trace['replay']=self.tools.input_sha256
            with (space.linked() if self.spatial else nullcontext()):
                try:rec,out,diag=self.screen(source)
                finally:
                    current=next((x for x in state['attempts'] if x['attempt']==self.attempt),None)
                    if self.spatial:
                        telemetry=space.audit(source,(current or {}).get('runner'))
                        trace['tool']=telemetry
                        if current:current['space']=telemetry
            if out is not None:
                for entity in rec['observed']['changed']:
                    if entity['guid'] not in known:state['candidate_only_ids'].append(entity['guid'])
                self.measure(info,rec,out)
            self.remember(rec,source,diag)
            previous=dict(code=source,version=self.attempt,source_sha=rec['code_sha256'],
                prior_candidate=rec.get('candidate_sha256'),status=rec['status'],error=rec.get('error'),
                warnings=diag['warnings'][:2],history=self.retry_data(rec,source,diag)['history'])
            hits=[e.get('symbol','') for e in diag['errors']+diag['warnings']]
            used=[k for k in self.catalog['symbols'] if k+'(' in source]
            self.symbols=list(dict.fromkeys(hits+used+self.symbols))[:12]
            info['api']=api.context(self.catalog,info['selected_guids'],self.symbols,max_bytes=3300)
            if out is None:
                if self.attempt==self.attempt_limit:return rec
                if (len(state.get('investigations',[]))<4 and rec['status']!='static_error' and
                    flow.fits(flow.remaining(self),'research_before_design')):
                    observed=open_survey.investigate(self,dict(info,failed=v12.excerpt(previous,3500)))
                continue
            while True:
                item,ledger=self.review(info,rec,previous)
                current=measured(item['binding'])
                rec['feedback']=current
                action=item['effective']
                if action in ('finish','hold'):
                    return dict(rec,status='candidate_only' if action=='finish' else 'review',verified_for_approval=False)
                if action=='repair':
                    previous.update(measured=current,untrusted_review=item['evidence'][:360])
                    # Identical state and unresolved obligations give no new signal.
                    if any(other.get('fingerprint')==ledger['fingerprint'] and
                        other.get('feedback',{}).get('fix')==current['fix'] for other in state['attempts'][:-1]):
                        raise Stopped('duplicate_diagnostic','Repeated measured geometry and same unresolved operands')
                    rec['fingerprint']=ledger['fingerprint']
                    break
                if action!='inspect_candidate' or 'focus' in previous or not self.recheck(info,rec,out,item,previous):
                    item['effective']='hold'
                    return dict(rec,status='review',verified_for_approval=False)
        return dict(rec,status='unresolved',verified_for_approval=False)


def instance(subject,model,seed,folder,uid,spatial=False):
    model.identity['options']=dict(core.OPTIONS,seed=seed)
    case=dict(subject,input_sha256=core.digest(subject['input_ifc']),
              conditions='Respect existing project units, objects and storeys.')
    job=Job(case,folder,model,seed,job_id=uid,library=True,attempts=3)
    job.arm='C'
    job.measured=job.judgment=job.linked=job.bounded=True
    job.additional_map=False
    job.parent=None
    job.spatial=spatial
    return job


def shared(subject,model,seed,root):
    uid=fingerprint([digest(subject['input_ifc']),subject['revision'],subject['request'],subject['selected_ids'],
                     model.identity['digest'],seed,core.OPTIONS,core.LIMITS])
    folder=root/uid
    if not folder.exists():
        job=instance(subject,model,seed,root,uid)
        job.result['readiness']=ready()
        info=observation=None
        try:
            info=job.discover()
            observation=open_survey.investigate(job,info)
            if observation['status']!='succeeded':
                observation=open_survey.investigate(job,dict(info,previous=observation))
            job.result['status']='shared'
        except Stopped as exc:job.result.update(status=exc.status,error=str(exc))
        except Exception as exc:job.result.update(status='infrastructure_failed',error=repr(exc))
        job.persist()
        snapshot=dict(info=info,observation=observation,uid=uid,remaining=flow.remaining(job),
            calls=len(job.result['calls']),attrs={k:getattr(job,k,None) for k in
            ('lookups','tokens','generated','seq','plan','catalog','symbols','attempt')},
            elapsed_ms=job.elapsed(),files={p.name:digest(p.read_bytes())for p in folder.iterdir() if p.is_file()})
        write(folder/'state.json',snapshot)
        write(folder/'seal.json',dict(sha256=fingerprint(snapshot)))
    snapshot=read(folder/'state.json')
    assert read(folder/'seal.json')['sha256']==fingerprint(snapshot) and uid==snapshot['uid']
    assert all(digest((folder/name).read_bytes())==h for name,h in snapshot['files'].items())
    return folder,snapshot


def run_policy(arm,subject,model,seed,jobs,uid):
    events=[]
    with bridge.isolated(arm=='W',events):
        if arm=='W':
            log,choice=prior.run_policy(arm,subject,model,seed,jobs,uid)
        else:
            assert arm in ('G','T')
            folder,snap=shared(subject,model,seed,jobs.parent/'shared')
            job=instance(subject,model,seed,jobs,uid,arm=='T')
            for file in snap['files']:
                if file!='result.json':shutil.copyfile(folder/file,job.path/file)
            job.result=dict(read(folder/'result.json'),job_id=uid,
                shared=dict(hash=fingerprint(snap),uid=snap['uid'],calls=snap['calls'],
                   elapsed_ms=snap['elapsed_ms'],remaining=snap['remaining']))
            for k,value in snap['attrs'].items():setattr(job,k,value)
            job.started=time.monotonic()-snap['elapsed_ms']/1000
            if job.result['status']=='shared':
                job.shared_info=snap['info']
                job.shared_observation=snap['observation']
                job.result['status']='running'
                log=job.run(None)
            else:log=job.result
            log.update(agent_version='minimal18',judgment=True,linked=True,bounded=True,selection_enabled=True,
                lookups=job.lookups,verified_for_approval=False,finished_at=utc(),reachability=intent.classify(log))
            choice=earlier.finalize(log)
            log['duration_ms']=job.elapsed()
            if choice['normal']:
                witness=choice['candidates'][-1]['decisions'][-1]['binding']
                assert witness['model_action']==witness['effective']=='finish' and witness['passed']
                assert not (witness['warnings'] or witness['violations'] or log['reachability']['blocked'])
                assert witness['candidate']==choice['candidate_id'] and log['status']=='candidate_only'
                choice['presentation']=witness['explanation']
        log['guest_checks']=events
        core.save(jobs/uid/'result.json',log)
        return log,choice
