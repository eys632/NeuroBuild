"""A candidate-independent contract joined to two trusted VM records. No test IDs or evaluator imports."""
import itertools, math
from .protocol import fingerprint
from . import intent
from experiments.minimal15 import binding as typed
from experiments.minimal15.units import eq,TOL
from experiments.minimal14.agent import linked_input

EPS=TOL['m']

def change_set(m,k):
    a,b=(m['details'][s] for s in ('original','candidate'))
    prior,now=(r['supplement']['frames'].get(k) for r in (a,b))
    fields=set(typed.changed_fields(m,k))
    if not prior or not now:return fields,['unconfirmed original pose '+k]
    p,q=prior['T'],now['T']
    if any(abs(p[i][j]-q[i][j])>1e-7 for i in range(3) for j in range(3)):fields.add('rotation')
    delta=[q[i][3]-p[i][3] for i in range(3)]
    if any(abs(x)>EPS for x in delta):fields.add('move')
    if prior['local']!=now['local'] and 'void' not in fields:fields.add('geometry')
    issues=[]
    vector=typed.movement(a['items'].get(k),b['items'].get(k))
    if 'move' in fields and ('rotation' not in fields and 'void' not in fields):
        if vector is None or math.dist(vector,delta)>EPS:issues.append('mesh versus origin conflict '+k)
        if not m['extra']['objects'].get(k,{}).get('rigid_translation'):issues.append('rigid motion unknown '+k)
    return fields,issues

def rights(scope,m,e):
    old,new=(m['details'][s] for s in ('original','candidate'))
    selected=scope['selection']
    hard=[];unknown=[];observed={};discard=[]
    for k in selected:
        fields,issues=change_set(m,k)
        observed[k]=sorted(fields);unknown+=issues
        allowed={v for r in scope['permissions'] if r['id']==k for v in r['fields']}
        needed={v for r in scope['permissions'] if r['id']==k and r['mode']=='required' for v in r['fields']}
        # Ambiguous language only permits an unresolved draft; it cannot authorize another edit.
        for f in sorted(fields-allowed):
            reason='outside scope '+f+' '+k
            (unknown if scope['warnings'] else hard).append(reason)
        for f in sorted(needed-fields):hard.append('missing required '+f+' '+k)
        if 'move' in fields:
            limits=[v for v in scope['requirements']if v['subject']==k and v['metric']=='displacement']
            d=typed.movement(old['items'].get(k),new['items'].get(k))
            if d and limits:
                for frame in {v['frame'] for v in limits}:
                    basis=scope['frames'][k]
                    if frame=='initial_local':
                        ref=old['supplement']['frames'].get(k)
                        if not basis or not ref or any(abs(ref['T'][i][j]-basis[i][j])>1e-6 for i in range(3)for j in range(3)):
                            unknown.append('missing or inconsistent initial frame')
                            continue
                        vector=typed.axes(d,basis)
                    else:vector=d
                    mask={v['axis'] for v in limits if v['frame']==frame}
                    if any(abs(v)>EPS and axis not in mask for axis,v in zip('XYZ',vector)):hard.append('unrequested displacement component '+k)
    graph=m['extra']['scoped_graph_unchanged']
    if not graph:unknown.append('protected graph difference')
    if set(e['changes']['modified'])-set(selected):hard.append('target outside selection')
    new_ids=set(e['changes']['added'])
    for r in m['extra']['graph_additions']:
        links=set(r['links'])
        if r['type']=='IfcRelContainedInSpatialStructure':
            if not links.intersection(new_ids) or any(k in old['items'] for k in links):unknown.append('new containment touches prior product')
        elif r['type']=='IfcRelVoidsElement':
            if not any({v['host'],v['feature']}==links for v in e['voids']):unknown.append('unbound void link')
        else:unknown.append('unclassified new relation '+r['type'])
    if e['new_count'] and scope['additions']!='yes':
        (unknown if scope['warnings'] else hard).append('unauthorized addition')
    if any(a['op']=='create' and a['mode']=='required' for a in scope['operations']) and not e['new_count']:
        hard.append('no physical addition')
    if any(v['host'] not in selected for v in e['voids']):hard.append('unselected subtraction')
    if len(e['voids'])>1:unknown.append('multiple cuts require a dedicated correspondence')
    return dict(allowed=scope['permissions'],observed=observed,discharged=discard,
                warnings=unknown,violations=hard,graph=graph)

def predicate(r,k,m,e,rights):
    from experiments.minimal16.verifier import predicate as basic
    objects=m['details']['candidate']['items']
    name=r['metric'];b=r.get('reference')
    if name=='linked_subtraction':
        links=[g for g in m['extra']['graph_additions']if g['type']=='IfcRelVoidsElement']
        voids=[v for v in e['voids']if v['host']==k and v['removed_volume']>0 and v['feature'] in e['changes']['added']]
        ok=len(links)==len(voids)==1 and set(links[0]['links'])=={k,voids[0]['feature']}
        return ok,dict(edges=links,removed=voids)
    if name in ('same_storey','top_support','relative_side','clear_facing'):
        if not b or b==k or b not in objects or k not in objects:return None,{}
        a,ref=objects[k],objects[b]
        if name=='same_storey':
            return (a['storey']==ref['storey'] if a['storey'] and ref['storey'] else None),dict(levels=[a['storey'],ref['storey']])
        if name=='top_support':
            area=sum(f['contact_m2'] for f in m['extra']['contacts'].get(k,[])if f['id']==b)
            offset=a['min'][2]-ref['max'][2]
            foot=m['extra']['objects'][k].get('xy_area_m2')
            if not foot:return None,{}
            return area>0 and abs(offset)<=EPS and abs(foot-area)<=1e-6,dict(gap_m=offset,actual_m2=area,footprint_m2=foot)
        if r['axis'] not in ('X','Y') or r['direction'] not in (-1,1):return None,{}
        i='XY'.index(r['axis'])
        left,right=(ref,a) if r['direction']==1 else (a,ref)
        gap=right['min'][i]-left['max'][i]
        info=dict(signed_gap_m=gap,sign=r['direction'])
        if name=='relative_side':return gap>=-EPS,info
        strip=next((x for x in m['extra']['facing']if x['subject']==k and x['reference']==b and x['axis']==r['axis']),None)
        span,z=[min(a['max'][j],ref['max'][j])-max(a['min'][j],ref['min'][j])for j in (1-i,2)]
        info.update(facing=strip,vertical_m=z,lateral_m=span)
        ok=(span>0 and z>0 and gap>0 and strip and strip['occupied']==0 and abs(strip['span']-span)<=EPS and abs(strip['gap']-gap)<=EPS)
        return bool(ok),info
    return basic(r,k,m,e,rights)

def compare(r,k,m,e,scope,access):
    metric=r['metric'];name=r.get('subject')
    obs=dict(original=e['base'],candidate=e['id'],jobs=m['job_ids'][:2],origin='independent',
             observed_id=k,subject=name,reference=r.get('reference'),metric=metric,unit=r['unit'],
             axis=r['axis'],frame=r['frame'],method='independent mesh and original comparison')
    if r['unit']=='predicate':
        hit,details=predicate(r,k,m,e,access)
        obs.update(value=hit,detail=details)
    else:
        if metric=='aligned':
            items=m['details']['candidate']['items']
            a,b=items[k],items[r['reference']]
            i='XYZ'.index(r['axis'])
            val=(a['min'][i]+a['max'][i]-b['min'][i]-b['max'][i])/2
            obs.update(value=[val],method='difference of facing interval centers')
        else:
            obs=typed.measurement(r,k,m,scope)
            obs.pop('measurement_id',None)
        obs['valid']=obs['value'] is not None
        hit=eq(obs,r)
        if metric=='gap':
            strip=next((a for a in m['extra']['facing']if a['subject']==k and a['reference']==r['reference']
                         and a['axis']==r['axis']),None)
            obs['clear_strip']=strip
            if hit:hit=bool(strip and strip['occupied']==0 and strip['span']>0)
    if r.get('mode')=='optional':
        field='move' if metric in ('displacement','distance','translated')else metric
        if field not in access['observed'].get(k,[]):
            obs.update(not_exercised=True)
            hit=True
    obs['valid']=hit is not None
    obs['measurement_id']=fingerprint(obs)
    return dict(requirement=r,observed=obs,state='unknown' if hit is None else 'supported' if hit else 'conflict')

def correspond(scope,m,e,access):
    ids=m['extra']['assembly']['ids']
    ordinary=[];groups={}
    for r in scope['requirements']:
        target=r['subject']
        if target.startswith('fresh'):
            groups.setdefault(target,[]).append(r)
        else:
            for k in (ids if target=='each' else [target]):
                ordinary.append(compare(r,k,m,e,scope,access))
    if not groups:return ordinary,[]
    if len(ids)!=len(groups) or len(ids)>8:return ordinary,['assignment cardinality']
    col=[[ [compare(r,k,m,e,scope,access)for r in rr]for k in ids]for rr in groups.values()]
    def score(order):return sum(c['state']!='supported' for i,j in enumerate(order)for c in col[i][j])
    order=min(itertools.permutations(range(len(ids))),key=score)
    best=[c for i,j in enumerate(order)for c in col[i][j]]
    # Each actual solid can witness only one complete tuple.
    return ordinary+best,(['assignment has no complete match']if score(order) else [])

def decide(scope,e,packet,m):
    if (not intent.valid(scope,packet['request'],packet['selection'],packet['source']) or not typed.linked(m,e)
         or e['id']!=packet['candidate'] or e['base']!=packet['source'] or e['id']==e['base']):
        raise ValueError('foreign candidate or altered original interpretation')
    access=rights(scope,m,e)
    hard=list(e['integrity'])+list(e['violations'])+access['violations']
    unknown=scope['warnings']+access['warnings']
    if e['risks']:unknown.append('positive solid intersection requires review')
    if any(v.startswith(('incomplete rendering','solid not measured','approximate overlap')) for v in e['uncertain']):
        unknown.append('incomplete or approximate geometry')
    if e['new_count']!=len(m['extra']['assembly']['ids']):unknown.append('incomplete assembly')
    for uid in m['extra']['assembly']['ids']:
        obj=m['extra']['objects'].get(uid,{})
        if not (obj.get('closed') and obj.get('level') and obj.get('outside_m2')==0):
            unknown.append('solid, storey or containment unknown')
        if not m['extra']['contacts'].get(uid):unknown.append('support unconfirmed')
    rows,problems=correspond(scope,m,e,access)
    # A literal comparison assumes every quantity is mandatory. It remains in the
    # ledger. Only a proved, wholly unused permission can resolve its conflict.
    access['unused']=[]
    for x in rows:
        r=x['requirement']
        if not x['observed'].get('not_exercised') or r['metric']!='displacement':continue
        for ob in e['observations']:
            if (ob['state']=='conflict' and r['span'][0]<=ob['span'][0]<ob['span'][1]<=r['span'][1]
                and ob['predicate']=='world bbox delta '+str(r['axis']) and ob['actual']==0
                and ob['target']==r['expected'][0] and r['mode']=='optional'
                and len(scope['selection'])==1 and r['subject']==scope['selection'][0]):
                key=ob['predicate']+' '+ob['quote']
                if key in hard:
                    hard.remove(key)
                    access['unused'].append(dict(observation=ob,reason='unchanged field, explicitly optional'))
    if not rows:unknown.append('no measured obligations')
    for r in rows:
        if r['state']=='supported':continue
        tag=r['requirement']['metric']+' '+r['observed']['observed_id']
        if r['state']=='conflict':hard.append(tag)
        else:unknown.append(tag)
    if problems:
        (hard if any(x['state']=='conflict' for x in rows) else unknown).extend(problems)
    # Invalid auxiliary queries are diagnostics, never positive evidence of free space.
    ancillary=[v for v in e['questions'] if v['scope']=='invalid_endpoints']
    def distinct(x):return list(dict.fromkeys(x))
    result=dict(passed=not (unknown or hard),checks=rows,rights=access,violations=distinct(hard),
                warnings=distinct(unknown),reasons=distinct(hard+unknown),base=e['base'],candidate=e['id'],
                probes=m['job_ids'][:],diagnostic=ancillary,
                explanation=typed.describe([x for x in rows if x['requirement']['unit']!='predicate'
                    and not x['observed'].get('not_exercised')],m))

    return reinforce(scope,m,e,result)

def receipt(scope,record):
    return fingerprint([scope['seal'],record['input_sha256'],record['candidate_sha256'],record['measurement']['job_ids'][:2]])

def assess(scope,record):
    from experiments.minimal16.invariants import validate
    validate(record['measurement'],source=scope['base'],candidate=record['candidate_sha256'],selected=scope['selection'])
    if record.get('evidence_binding',receipt(scope,record))!=receipt(scope,record):
        raise ValueError('record belongs to another interpretation')
    frames={k:{'T':v} for k,v in scope['frames'].items() if v}
    e,data=linked_input(scope['request'],scope['selection'],record,frames)
    return e,data,decide(scope,e,data,record['measurement'])

def reinforce(t,m,e,d):
    """Can only withhold an otherwise eligible result. Also usable on a V response."""
    from copy import deepcopy
    from experiments.minimal16 import intent as language
    d=deepcopy(d)
    access=d['rights']; observed=access['observed']
    extra=m['extra'];delta=m['details']['delta']
    prior,after=[m['details'][s]['items']for s in ('original','candidate')]
    why=list(d['reasons'])
    ids=set(extra['assembly']['ids'])
    edges=extra['graph_additions'];features={v['feature'] for v in e['voids']}
    if (not typed.linked(m,e) or not access['graph'] or not extra['scoped_graph_unchanged']
        or delta['deleted'] or delta['removed_roots'] or set(delta['modified'])-set(t['selection'])):
        why.append('prior identity, field or graph not preserved')
    if (ids&features or (ids|features)&prior.keys() or set(delta['added'])!=ids|features
        or set(delta['new_roots'])!=ids|features|{g['id'] for g in edges}):
        why.append('unassigned product, feature or relation root')
    if any(not any(a['op']=='cut' and a['id']==v['host'] for a in t['operations']) or
           not any(g['type']=='IfcRelVoidsElement' and set(g['links'])=={v['host'],v['feature']} for g in edges)
           for v in e['voids']):why.append('subtraction not independently authorized')
    if 'closure'in t and t['closure']!=fingerprint([t[k]for k in ('clauses','operations','permissions','requirements',
                        'temporary','objects','links','rejected')]):why.append('changed interpretation graph')
    for r in t['requirements']:
        rows=[x for x in d['checks'] if x['requirement']==r]
        subjects=sorted(ids) if r['subject']=='each' else [r['subject']]
        if not rows or (not r['subject'].startswith('fresh') and
                   sorted(x['observed']['observed_id']for x in rows)!=subjects):why.append('incomplete '+r['metric'])
    for x in d['checks']:
        f=x['observed']
        if (f['measurement_id']!=fingerprint({k:v for k,v in f.items()if k!='measurement_id'})
            or f['original']!=t['base'] or f['candidate']!=d['candidate'] or f['jobs']!=m['job_ids'][:2]
            or x['requirement'] not in t['requirements'] or x['state']!='supported'):
            why.append('unsupported or stale measurement '+f['metric'])
    grants=[]
    for op in t['operations']:
        if not language.match(language.SIGNS[op['op']],op['quote']):why.append('missing source action')
        if (op['id']=='fresh')!=(op['op']=='create'):why.append('operation domain mismatch')
        field='void' if op['op']=='cut' else op['op']
        if field=='create':continue
        if not any(p['id']==op['id'] and p['clause']==op['clause'] and field in p['fields']
                   and p['mode']==op['mode'] for p in t['permissions']):why.append('missing field grant')
        grants.append(dict(id=op['id'],field=field,source=op['quote'],mode=op['mode'],changed=field in observed.get(op['id'],[])))
    adds=[a for a in t['operations']if a['op']=='create']
    count=[r for r in t['requirements']if r['metric']=='count']
    if ids:
        groups={x['requirement']['subject']for x in d['checks']if x['requirement']['subject'].startswith('fresh')}
        if not adds or (len({a['clause'] for a in adds})>1 and len(groups)!=len(ids)):
            why.append('ambiguous creation source')
        if not count or any(r['expected']!=len(ids) for r in count):why.append('unproved physical count')
    if adds and not ids:why.append('missing addition')
    actual=[]
    for k in sorted(ids):
        obj=extra['objects'].get(k,{})
        rows=[x for x in d['checks'] if x['observed']['observed_id']==k]
        tags={x['requirement']['metric']for x in rows}
        level=obj.get('level')
        if (not obj.get('closed') or not level or after[k]['storey']!=level or not extra['contacts'].get(k)
           or not tags.intersection({'rectangular_prism','vertical_round'}) or obj.get('outside_m2')!=0):
            why.append('addition geometry, containment or support incomplete')
        if language.match(r'같은\s*층|same (?:level|storey)',t['request']) and 'same_storey' not in tags:
            if len(t['selection'])!=1 or prior[t['selection'][0]]['storey']!=level:why.append('unproved level')
        actual.append(dict(id=k,source=[a['quote'] for a in adds],count_source=[r['quote']for r in count],level=level,
            shape=obj,contacts=extra['contacts'].get(k),links=[g for g in edges if k in g['links']],
            witness=[x['observed']['measurement_id'] for x in rows]))
    # A rejected creation on an existing id cannot be dismissed by looking at that id alone.
    exclusions=[];access['discharged']=[]
    for r in t['rejected']:
        key=r['id'];field='void' if r['op']=='cut' else r['op']
        proof=dict(original=e['base'],candidate=e['id'],jobs=m['job_ids'][:2],source=t['seal'],
                   graph=access['graph'],fields=observed.get(key),prior=key in prior)
        if field=='create':
            proof.update(added=delta['added'],roots=delta['new_roots'],full_inventory=actual,features=e['voids'],relations=edges)
            cleared=(key in prior or (key=='fresh' and not ids)) and (not ids or bool(count and adds and actual))
        else:
            cleared=key in observed and field not in observed[key] and field in ('move','name','geometry','properties','relations','rotation','void')
        if not cleared:why.append('rejected operation not disproved '+key+' '+field)
        exclusions.append(dict(proposal=r,proof=proof,proven=bool(cleared and not why)))
    for x in exclusions:
        if why:x['proven']=False
        if x['proven']:access['discharged'].append(dict(x,original=e['base'],candidate=e['id'],jobs=m['job_ids'][:2]))
    if any(not x['proven'] for x in exclusions):why.append('rejected proposal not independently cleared')
    new=list(dict.fromkeys(s for s in why if s not in d['reasons']))
    d['warnings']+=new
    d['reasons']+=new
    d['passed']=d['passed'] and not why
    d['object_proof']=dict(valid=not why,reasons=list(dict.fromkeys(why)),grants=grants,rejections=exclusions,
        additions=actual,features=e['voids'],relations=edges,prior_changes=observed,interpretation=t['seal'],
        requirements=fingerprint(d['checks']),original=e['base'],candidate=e['id'])
    return d
