"""Evidence-only screening and partial ordering of provisional IFCs. No publication capability."""
from .evidence import compact, round_facts
from backend.web_contract import fields,choice,many,TEXT

CHECKS=fields(action=choice('finish','repair','inspect_base','inspect_candidate','ask'),
              evidence={'type':'string','maxLength':400},
              coverage=many(fields(quote=TEXT,category=choice('explicit','semantic'),
                                   finding=choice('supported','conflict','unknown'),basis=TEXT),5))

def brief(e,limit=5300):
    """Keep whole records; reduce secondary detail before dropping questions."""
    out={k:e[k] for k in ('attempt','id','base','units','integrity','violations','uncertain',
                             'observations','new_count','risks','voids','unknown') if k in e}
    out['scope']='Unverified beyond sampled evidence. Expectations are not user constraints.'
    out['omitted']={}
    for k in ('questions','facts','near'):
        out[k]=[]
        for row in e.get(k,[]):
            obj=round_facts(row)
            if len(compact(out).encode())+len(compact(obj).encode()) > limit-120:
                out['omitted'][k]=out['omitted'].get(k,0)+1
            else:out[k].append(obj)
    return round_facts(out)

def checks(e,decision):
    rows=[]
    for x in decision.get('coverage',[])[:5]:
        if not isinstance(x,dict):continue
        quote=x.get('quote')
        if not isinstance(quote,str) or not quote.strip() or quote not in e['requirements']['verbatim']:continue
        rows.append(dict(x,origin='model assessment only'))
    return rows

def act(e,decision):
    """Only verified integrity/physical violations can force a repair.
    Critical uncertainty withholds acceptance without forcing a new design.
    """
    action=decision['action']
    if action!='finish':return action
    if e['integrity'] or e['violations']:return 'repair'
    if e['risks'] or any(q['finding']=='conflict' for q in checks(e,decision)):
        return 'hold'
    if any(v.startswith(('product count','no measured','incomplete rendering','solid not measured'))
           for v in e['uncertain']):return 'hold'
    return action

def annotate(e,rec):
    decisions=rec.get('self_observations',[])
    last=decisions[-1] if decisions else {}
    e['decisions']=decisions
    e['coverage']=checks(e,last)
    e['model_action']=last.get('action')
    e['action']=last.get('effective',last.get('action'))
    e['confirmed']=[x['quote'] for x in e['observations'] if x['state']=='supported']
    if e['integrity']:status='blocked'
    elif e['violations']:status='partial' if e['confirmed'] else 'wrong'
    elif e['risks']:status='partial'
    elif e['action']=='ask':status='ask'
    elif (e['confirmed'] and not e['uncertain'] and e['action']=='finish' and
          not any(x['finding']!='supported' for x in e['coverage'])):status='verified'
    else:status='review'
    e['status']=status
    e['ready_for_approval']=False
    return e

def compare(a,b):
    def diff(k):return sorted(set(b[k])-set(a[k]))
    def edits(row):return set(row.get('changes',{}).get('modified',[]))
    def plausibility(row):return {c['quote'] for c in row['coverage'] if c['finding']=='supported'}
    return dict(previous=a['attempt'],current=b['attempt'],same_geometry=bool(a['fingerprint']) and a['fingerprint']==b['fingerprint'],
                kept=sorted(set(a['confirmed'])&set(b['confirmed'])),gained=diff('confirmed'),
                lost=sorted(set(a['confirmed'])-set(b['confirmed'])),new_violations=diff('violations'),
                resolved=sorted(set(a['violations'])-set(b['violations'])),
                newly_edited=sorted(edits(b)-edits(a)),new_uncertainty=diff('uncertain'),
                lost_model_support=sorted(plausibility(a)-plausibility(b)),
                risks=[len(a['risks']),len(b['risks'])],transition=[a['status'],b['status']])

def dominates(a,b):
    # No arbitrary weights. A model preference or an extra hypothesis is never a dominance relation.
    def evidence(v):
        return (set(v['confirmed']),set(v['uncertain']),{str(x[0]) for x in v['risks']})
    x,y,z=evidence(a)
    p,q,r=evidence(b)
    return x>=p and y<=q and z<=r and (x>p or y<q or z<r)

def select(candidates,outcome,last_attempt,retain):
    selected=None
    status='failed'
    reason='no eligible measured candidate'
    last=next((x for x in candidates if x['attempt']==last_attempt),None)
    pool=candidates if retain else ([last] if last else [])
    safe=[x for x in pool if not x['integrity'] and not x['violations']]
    frontier=[x for x in safe if not any(dominates(other,x) for other in safe)]
    stopped=outcome in ('budget','duplicate_code','duplicate_diagnostic','unresolved')
    if outcome in ('execution_blocked','infrastructure_failed','cancelled','unverified'):
        status,reason='blocked','execution, integrity or measurement boundary'
    elif outcome=='needs_info':
        status,reason='ask','essential user decision requested'
    elif frontier:
        # Differing support is kept visible. Pick only a review focus, never grant approval.
        completed=[x for x in frontier if x['action']=='finish']
        selected=(completed or frontier)[0]
        status=selected['status']
        reason='undominated candidate, effective finish' if completed else 'review only, no effective finish'
        if len({x['fingerprint'] for x in frontier})>1:
            reason+='; alternative geometries remain for comparison'
            status='review'
    elif pool:
        status='blocked' if all(x['integrity'] for x in pool) else ('partial' if any(x['status']=='partial' for x in pool) else 'wrong')
        reason='no candidate free of measured or integrity conflicts'
    normal=bool(selected and selected['action']=='finish' and outcome=='candidate_only' and not selected['risks'])
    return dict(selected=selected['attempt'] if selected else None,
                candidate_id=selected['id'] if selected else None,normal=normal,
                status=status,reason=reason,budget_or_stop=stopped,termination=outcome,
                verified_for_approval=False,candidates=candidates,
                alternatives=[x['attempt'] for x in frontier],
                comparisons=[compare(a,b) for a,b in zip(candidates,candidates[1:])])
