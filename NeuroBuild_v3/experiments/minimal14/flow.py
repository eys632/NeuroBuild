"""Bounded execution controls. Pure functions, no task IDs, referee or model access."""
import json
from backend.autonomous_agent import LIMITS
from . import physics

def remaining(job):
    return dict(calls=LIMITS['model_calls']-len(job.result['calls']),
        investigations=4-len(job.result.get('investigations',[]))-job.result.get('remeasured',0),
        lookups=LIMITS['lookup_calls']-job.lookups,
        generated=LIMITS['generated_tokens']-job.generated,total=LIMITS['total_tokens']-job.tokens,
        ms=LIMITS['seconds']*1000-job.elapsed())

def fits(left,stage):
    # Worst-case token envelope for each call, including output and input context.
    # Time reserves are soft; Job.check and the isolated per-run deadline are mandatory.
    need={'design':(2,4,4096+770,32768,45000),'optional':(2,2,650+770,32768,22000),
          'inspect':(2,2,1024+770,32768,30000),'research_before_design':(3,5,1024+4096+770,49152,60000)}
    if stage in ('inspect','research_before_design') and left['investigations']<=0:return False
    return all(left[k]>=v for k,v in zip(('calls','lookups','generated','total','ms'),need[stage]))

def authorize(item,linked,ledger):
    if item['effective']=='repair' and not (item.get('violations') or ledger['integrity'] or ledger['violations']):
        return 'hold','unsupported repair request'
    if not item['effective'].startswith('inspect'):return item['effective'],item.get('reason','recorded decision')
    if ledger['integrity'] or ledger['violations']:
        return 'repair','measured conflict supersedes reinspection'
    # The old schema lacks a typed research target; only allow an explicitly open, quoted claim.
    open_parts={c.get('part') if linked else c.get('quote') for c in item.get('coverage',[])
        if c.get('finding')=='unknown' and c.get('quote') and c['quote'] in ledger['requirements']['verbatim']}
    if not open_parts:return 'hold','no open user condition for inspection'
    if linked:
        p=item.get('probe') or {}
        if p.get('part') not in open_parts or not all(isinstance(p.get(k),str) and len(p[k].strip())>=6 for k in ('observation','impact')):
            return 'hold','no specific new observation and decision impact'
    elif not item.get('evidence','').strip():
        return 'hold','missing research purpose'
    return item['effective'],'open clause for investigation'

def probe_key(query):
    # Identical physical query with a new expectation is the same measurement.
    v={k:q for k,q in query.items() if k not in ('expect','max_distance')}
    if v.get('op')=='path' and sorted((v['start'],v['end']))[0]==v['end']:
        v['start'],v['end']=v['end'],v['start']
    return json.dumps(v,sort_keys=True,ensure_ascii=False)

def usable(entry):
    facts=entry.get('result',{})
    if not facts or 'unknown' in entry or facts.get('limitation'):return False
    if entry['query']['op']=='path':
        return (facts.get('endpoint_access')==[True,True] and
                type(facts.get('connected')) is bool and entry['query']['start']!=entry['query']['end'])
    return True

def new_queries(proposed,entries):
    seen={probe_key(i['query']):i for i in entries}
    fresh=[]
    cached=[]
    invalid=[]
    if type(proposed)!=list or len(proposed)>4:return [],[],['invalid number of measurements']
    for i,q in enumerate(proposed):
        if not physics.base._query(q):
            invalid.append(i)
            continue
        key=probe_key(q)
        if key in seen:
            if seen[key]:
                if usable(seen[key]):cached.append(seen[key])
                else:invalid.append(i)
        else:
            fresh.append(q)
            seen[key]=None
    return fresh,cached,invalid

def combine(current,extra):
    if any(current[k]!=extra[k] for k in ('input_sha256','candidate_sha256')):
        raise ValueError('foreign measurement')
    for side in ('original','candidate'):
        a,b=(v['details'][side] for v in (current,extra))
        if a['sha256']!=b['sha256'] or a['items']!=b['items']:raise ValueError('changed measurement target')
    part=extra['details']['candidate']['queries']
    current['job_ids']=current['job_ids']+extra['job_ids']
    current.setdefault('secondary',[]).append(extra)
    current['details']['candidate']['queries'].extend(part)
    current['unknown'].extend(extra['unknown'])
    current['extra']['unknown'].extend(extra['extra']['unknown'])
    return any(usable(q) for q in part)

def trace(log):
    """Attach the logged next action to the actual review that requested it, including failed attempts."""
    calls=log['calls']
    observations=set()
    executed={}
    probes=iter(log.get('investigations',[]))
    for i,call in enumerate(calls,1):
        if call['stage']!='investigate':continue
        probe=next(probes,None)
        if probe is None:continue
        normalized=' '.join(probe.get('observation','').split())
        key=probe['input_sha256'],probe['scope'],normalized
        executed[i]=bool(probe['status']=='succeeded' and normalized and key not in observations)
        if executed[i]:observations.add(key)
    for rec in log['attempts']:
        decisions=rec.get('self_observations',[])
        indices=[i for i,c in enumerate(calls,1) if c['attempt']==rec['attempt'] and c['stage']=='observe']
        for n,(d,i) in enumerate(zip(decisions,indices)):
            x=d.setdefault('control',{})
            x['call']=i
            x['remaining']=calls[i-1]['remaining']
            x.setdefault('reason',d.get('reason','comparison policy'))
            x.setdefault('probe',d['evidence'] if d['action'].startswith('inspect') else None)
            x.setdefault('reused',False)
            x.setdefault('novel',executed.get(i+1))
            x['decision_changed']=decisions[n+1]['effective']!=d['effective'] if n+1<len(decisions) else None
            next_call=calls[i]['stage'] if i<len(calls) else log['status']
            x['actual']='remeasured' if x.get('measured_jobs') else next_call
            if next_call=='repair' and d['effective'].startswith('inspect'):
                x['reason']='comparison flow: investigation cap fell through to rewrite'
        if rec.get('candidate_sha256') and not decisions:
            rec['unreviewed_reason']=log.get('error') or log['status']
