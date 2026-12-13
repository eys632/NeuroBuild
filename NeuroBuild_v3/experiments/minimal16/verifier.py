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
    for r in scope['rejected']:
        k=r['id'];op=r['op']
        if k=='fresh' and op=='create':unchanged=not e['new_count']
        else:unchanged=k in observed and ('void' if op=='cut' else op) not in observed[k]
        if graph and unchanged and not scope['warnings'] and not unknown and not hard:
            discard.append(dict(proposal=r,original=scope['base'],candidate=e['id'],jobs=m['job_ids'][:2],
                                proof='no field delta; protected graph, pose and mesh compared'))
        else:unknown.append('rejected proposal not independently cleared '+k+' '+op)
    return dict(allowed=scope['permissions'],observed=observed,discharged=discard,
                warnings=unknown,violations=hard,graph=graph)

def predicate(r,k,m,e,rights):
    o=m['extra']['objects'].get(k,{})
    asm=m['extra']['assembly']
    items=m['details']['candidate']['items']
    name=r['metric'];ref=r.get('reference')
    if name=='translated':
        return 'move' in rights['observed'].get(k,[]),dict(changed=rights['observed'].get(k))
    if name=='added':return bool(asm['ids']),dict(ids=asm['ids'])
    if name=='protected':
        ok=rights['graph'] and not (rights['violations'] or rights['warnings'] or e['integrity'])
        return (True if ok else None),dict(graph=rights['graph'],changed=rights['observed'])
    if name=='rectangular_prism':
        return bool(o.get('closed') and o.get('vertical_prism') and o.get('fills_bounds') and
                    o.get('xy_corners')==4 and o.get('xy_holes')==0),dict(extents=o.get('axis_extent_m'),fills=o.get('fills_bounds'))
    if name=='vertical_round':
        a=o.get('radial_range_m')
        if not a:return None,{}
        return bool(o.get('extruded_fill') and o.get('vertical_prism') and abs(a[1]-a[0])<=EPS and
                    o.get('compactness',0)>.99 and not o.get('xy_holes')),dict(radii=a,compactness=o.get('compactness'))
    if name=='floor_contact':
        return bool(o.get('base_gap_m')==0 and (o.get('support_m2') or 0)>0),dict(gap=o.get('base_gap_m'),area=o.get('support_m2'))
    if name=='centered_on':
        refitem=items.get(ref)
        if not refitem or not o.get('xy_center_m'):return None,{}
        xy=[(lo+hi)/2 for lo,hi in zip(refitem['min'][:2],refitem['max'][:2])]
        contacts=m['extra']['contacts'].get(k) or []
        area=sum(v['contact_m2'] for v in contacts if v['id']==ref)
        off=math.dist(xy,o['xy_center_m'])
        return (off<=EPS and area>0 and abs(area-o['xy_area_m2'])<1e-6 and refitem['storey']==o['level']),dict(center_offset=off,contact=area)
    if name in ('through','rectangular_section','curved_section'):
        c=next((v for v in m['extra']['cuts'] if v['host']==k),None)
        if not c:return None,{}
        ok=(c['full_depth'] and c['volume_balanced'] and c['regions']==1 and (c.get('unobstructed_m2') or 0)>0
            and abs(c['unobstructed_m2']-c['through_m2'])<=1e-6 and abs(c.get('bottom_gap_m',1))<=EPS)
        if name=='through':return bool(ok),c
        if not ok:return None,c
        if name=='rectangular_section':
            return c.get('profile_vertices')==4 and abs(c['width_m']*c['height_m']-c['through_m2'])<=1e-6,c
        # A few sampled heights are insufficient to certify the actual curve.
        return None,c
    if name in ('connected','orthogonal_turn'):
        slices=asm.get('slices',[])
        info={a:asm.get(a) for a in ('xy_regions','joined_m','overlap_m2','xy_reflex','xy_holes','slices')}
        if len(slices)!=2 or any('unknown' in v for v in slices):return None,info
        contiguous=(asm['xy_regions']==1 and all(v['xy_regions']==1 for v in slices)
                    and (len(asm['ids'])==1 or asm['joined_m']>0) and asm['overlap_m2']<=1e-7)
        if name=='connected':return contiguous,info
        ok=all(v['xy_reflex']==1 and v['xy_holes']==0 for v in [asm]+slices)
        aligned=all(m['extra']['objects'][uid].get('fills_bounds') for uid in asm['ids'])
        return (False if not contiguous or not ok else True if aligned else None),info
    if name=='adjacent':
        return None,dict(distance=o.get('near_selected_m'),axes=o.get('selected_overlap_axes_m'),
                         limitation='no authorized proximity threshold')
    if name=='free_space':
        return None,dict(queries=e['questions'],limitation='no human clearance criterion or validated endpoints')
    return None,dict(limitation='semantic use cannot be established from mesh')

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
    return dict(passed=not (unknown or hard),checks=rows,rights=access,violations=distinct(hard),
                warnings=distinct(unknown),reasons=distinct(hard+unknown),base=e['base'],candidate=e['id'],
                probes=m['job_ids'][:],diagnostic=ancillary,
                explanation=typed.describe([x for x in rows if x['requirement']['unit']!='predicate'
                    and not x['observed'].get('not_exercised')],m))

def assess(scope,record):
    frames={k:{'T':v} for k,v in scope['frames'].items() if v}
    e,data=linked_input(scope['request'],scope['selection'],record,frames)
    return e,data,decide(scope,e,data,record['measurement'])
