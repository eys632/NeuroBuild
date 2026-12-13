"""Research only. D14 unchanged for baseline, one decision maker for new designs."""
import json
from backend.autonomous_agent import Stopped,compact
from backend.web_contract import fields,choice
from experiments.minimal14 import agent as earlier,flow,proof
from experiments.minimal12 import agent as v12,api
from experiments.root_cause_11 import minimal
from . import binding,intent,measure as physics
from .protocol import core,write

def per_subject(ask):
    """Fixed fields per selected ID. Missing authority is represented explicitly."""
    def request(stage,system,data,limit,schema):
        if stage!='lookup':return ask(stage,system,data,limit,schema)
        quote=choice('no',*data['clauses'])
        slots=list(data['selected'])
        extra={k:fields(**{f:quote for f in intent.EDIT}) for k in slots}
        fields_after={k:v for k,v in schema['properties'].items() if k!='edits'}
        policy=system.replace('For selected subjects give one row per editable field.',
            'For each selected subject and each existing field, choose its authorizing Q key or no. '
            'Values describe existing subjects only, not additions. Never grant an edit on the basis of its feasibility.')
        raw=ask(stage,policy,data,limit,fields(**extra,**fields_after))
        if not raw:return raw
        reply=json.loads(raw)
        edits=[]
        for k in slots:
            rows=[dict(subject=k,field=f,clause=q) for f,q in reply.pop(k).items() if q!='no']
            edits.extend(rows or [dict(subject=k,field='preserve',clause=next(iter(data['clauses'])))])
        return compact(dict(edits=edits,**reply))
    return request


class Job(earlier.Job):
    def discover(self):
        def ask(*args):return self.ask(self.designer,*args)
        first=intent.entry(ask,self.case,self.parent)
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
        scope=intent.refine(per_subject(ask),first,info,self.catalog)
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
        if self.additional_map:
            scene=physics.scene(self.case['input_ifc'],self.case['selected_ids'],self.tick)
            if scene['input_sha256']!=scope['base']:raise Stopped('unverified','map source')
            self.result['scene']=scene
            self.persist()
        return info

    def limited(self,info,observation,feedback):
        msg=super().limited(info,observation,feedback)
        if self.additional_map:msg['original_spatial_map']=self.result['scene']['map']
        return msg

    def review(self,info,rec,previous):
        ledger,data=earlier.linked_input(info['request'],info['selected_guids'],rec,self.catalog['frames'])
        data['untrusted_defaults']=self.plan.get('proposed_defaults','')[:500]
        schema=proof.schema(data)
        schema['properties']['checks']['maxItems']=min(24,max(8,len(data['parts'])))
        if 'investigation' in previous:data['untrusted_investigation']=v12.excerpt(previous['investigation'],1450)
        if 'focus' in previous:data['follow_up']=previous['focus']
        raw=self.ask(self.designer,'observe',proof.REVIEW+earlier.ROLES,data,770,schema)
        if not raw:raise Stopped('format_error','Incomplete observation')
        item=json.loads(raw)
        result=binding.evaluate(ledger,data,rec['measurement'],item,self.result['intent'],True,True)
        item.update(binding=result,unknown=result['warnings'],reported_role=item['role'],
                    role_source='original permissions',verification_scope='Only independent, bound observations',
                    **{k:result[k] for k in ('effective','reason','coverage','violations')})
        for row in item['coverage']:row['probes']=list(row['probes'])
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
    log.update(agent_version='minimal15',judgment=True,linked=True,bounded=True,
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
