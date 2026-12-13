"""Join immutable, original-bound requirements to individual independent observations."""
from copy import deepcopy
from itertools import permutations
from math import dist,isclose
from .intent import authority,valid
from .units import eq,TOL,KIND
from experiments.minimal14 import proof,agent as prior
from experiments.minimal13 import evidence
from .protocol import fingerprint

def ordered(rows):
    return list(dict.fromkeys(rows))

def movement(before,now):
    if not before or not now or 'min' not in now or 'min' not in before:return None
    return evidence.movement(now,before)

def axes(v,matrix):
    # Projection onto the ORIGINAL object's basis. Never transform a displacement as a point.
    return [sum(matrix[i][j]*v[i] for i in range(3)) for j in range(3)]

def linked(m,e):
    d=m['details']
    return (m['input_sha256']==e['base']==d['original']['sha256'] and
            m['candidate_sha256']==e['id']==d['candidate']['sha256'] and
            m['job_ids'][:2]==[d['original']['job_id'],d['candidate']['job_id']] and
            list(e['probes'])==m['job_ids'] and all(x['id'] in d['candidate']['items'] for x in e['facts']))

def changed_fields(m,k):
    a,b=(m['details'][side] for side in ('original','candidate'))
    old,new=a['items'].get(k),b['items'].get(k)
    if not old or not new:return ['existence']
    changes=[]
    if old['name']!=new['name']:changes.append('name')
    if old.get('mesh')!=new.get('mesh'):
        if any(v['host']==k for v in m['details']['delta']['void_changes']):changes.append('void')
        elif m['extra']['objects'].get(k,{}).get('rigid_translation') and movement(old,new) is not None:changes.append('move')
        else:changes.append('geometry')
    if old.get('storey')!=new.get('storey') or old.get('property_links')!=new.get('property_links'):changes.append('relations')
    return changes

def scope(intent,e,m):
    rights=authority(intent)
    hard=[];unknown=[w for w in intent['warnings'] if not w.startswith(('unresolved physical','unbound token','direction not','component mismatch'))]
    observed={}
    for k in set(e['changes']['modified'])|set(rights):
        actual=changed_fields(m,k)
        observed[k]=actual
        granted=rights.get(k,set())
        for field in set(actual)-granted:
            label='change outside positive scope '+k+' '+field
            # Uncertain original interpretation is never enough to force a repair.
            if k not in rights:hard.append(label)
            else:unknown.append(label)
        if granted-set(actual):unknown.append('authorized change not observed '+k+' '+','.join(sorted(granted-set(actual))))
    if e['new_count'] and intent['additions']!='yes':unknown.append('no authority for new solids')
    if not e['new_count'] and intent['additions']=='yes':unknown.append('authorized addition not observed')
    if not m['extra']['scoped_graph_unchanged']:unknown.append('protected graph difference')
    if e['changes']['deleted'] or e['changes']['removed_roots']:hard.append('deleted protected subject')
    return dict(observed=observed,violations=hard,warnings=unknown,
        role='none' if not rights else ('target' if any(rights.values()) else 'reference'))

def measurement(req,k,m,intent):
    a,b=(m['details'][side] for side in ('original','candidate'))
    old,now=a['items'].get(k),b['items'].get(k)
    extra=m['extra']
    obs=extra['objects'].get(k,{})
    axis=req['axis']
    metric=req['metric']
    frame=req['frame']
    ref=req.get('reference')
    unit=KIND.get(metric,'m')
    y=None
    method='unavailable'
    if metric=='count':
        y=len(extra['assembly']['ids'])
        method='physical element count proxy'
    elif not now:pass
    elif metric=='name' and old:
        y=now['name'];method='ID-bound IFC Name'
    elif metric in ('distance','displacement') and old:
        v=movement(old,now)
        if v is not None and obs.get('rigid_translation'):
            method='rigid translation of both world bounds'
            if frame=='initial_local':
                matrix=intent['frames'].get(k)
                if matrix:
                    v=axes(v,matrix)
                    method+=' projected on baseline axes'
                else:v=None
            if v is not None:
                if metric=='distance':y=[dist(v,[0.,0.,0.])]
                elif axis in ('X','Y','Z'):y=[v['XYZ'.index(axis)]]
    elif metric=='gap' and ref and axis in ('X','Y','Z') and req.get('direction'):
        anchor=b['items'].get(ref)
        if anchor and anchor.get('vertical_prism') and now.get('vertical_prism') and frame=='world':
            n='XYZ'.index(axis)
            y=[now['min'][n]-anchor['max'][n] if req['direction']>0 else anchor['min'][n]-now['max'][n]]
            method='signed facing world bounding planes; alignment separate'
    elif metric=='center' and obs.get('xy_center_m') and frame=='world':
        method='projected area centroid in XY'
        if axis=='XY':y=obs['xy_center_m']
        elif axis=='XYZ' and obs.get('vertical_prism'):
            y=obs['xy_center_m']+[(now['min'][2]+now['max'][2])*.5]
            method+=' and vertical prism midplane'
    elif metric in ('radius','diameter'):
        r=obs.get('radial_range_m')
        if (r and abs(r[1]-r[0])<=1e-6 and obs.get('vertical_prism') and
                obs.get('compactness',0)>.99 and obs.get('xy_holes')==0 and obs.get('xy_regions')==1):
            y=[r[0]*(2 if metric=='diameter' else 1)]
            method='radial mesh sample; dense regular polygons not distinguished'
    elif metric in ('size','width','depth','height') and frame=='world' and obs.get('axis_extent_m'):
        extent=obs['axis_extent_m']
        y=extent if metric=='size' else [extent[('width','depth','height').index(metric)]]
        method='world AABB extent'
    elif metric in ('area','volume') and now.get('closed'):
        key='surface_m2' if metric=='area' else 'volume_m3'
        if now.get(key) is not None:y=[now[key]]
        method='closed triangulated solid '+key
    return dict(measurement_id=fingerprint([m['job_ids'][:2],k,metric,axis,frame,ref]),subject=req['subject'],observed_id=k,metric=metric,unit=unit,value=y,frame=frame,axis=axis,reference=ref,
        method=method,valid=y is not None,origin='independent',original=m['input_sha256'],candidate=m['candidate_sha256'],
        jobs=list(m['job_ids'][:2]))

def compare(req,k,m,intent):
    obs=measurement(req,k,m,intent)
    permitted=(k==req['subject'] and k in intent['selection']) or (
        req['subject']=='new' and (k in m['extra']['assembly']['ids'] or req['metric']=='count' and k=='group'))
    hit=eq(obs,req) if permitted else None
    return dict(requirement=req,observed=obs,state='supported' if hit else ('unknown' if hit is None or req.get('proxy') else 'conflict'))

def quantities(intent,m):
    checks=[]
    unknown=list(w for w in intent['warnings'] if w.startswith(('unresolved physical','unbound token','direction not','component mismatch')))
    hard=[]
    ids=m['extra']['assembly'].get('ids',[])
    centers=[]
    for req in intent['requirements']:
        if req['subject']!='new':checks.append(compare(req,req['subject'],m,intent))
        elif req['metric']=='count':checks.append(compare(req,'group',m,intent))
        elif req['metric']=='center':centers.append(req)
        elif ids:
            for k in ids:checks.append(compare(req,k,m,intent))
        else:unknown.append('no measured physical object for '+req['metric'])
    if centers:
        # Distinct placements require a bijection; one measured centre cannot serve two claims.
        if len(centers)!=len(ids) or len(ids)>8:unknown.append('no one-to-one correspondence of centers')
        else:
            fits=[[compare(q,k,m,intent) for k in ids] for q in centers]
            perm=next((p for p in permutations(range(len(ids))) if all(fits[i][j]['state']=='supported'
                       for i,j in enumerate(p))),None)
            if perm is None:unknown.append('no complete match for center set')
            for i,j in enumerate(perm or range(len(ids))):
                row=fits[i][j]
                if perm is None:row['state']='unknown'
                checks.append(row)
    for c in checks:
        req=c['requirement']
        if c['state']=='supported':continue
        issue=req['metric']+' '+str(c['observed']['observed_id'])+' '+str(req.get('literal',''))
        # Ambiguous correspondence / physical proxies can only defer.
        if c['state']=='conflict' and req['metric'] in ('displacement','distance','name') and not unknown:
            hard.append(issue)
        else:unknown.append(issue)
    return checks,unknown,hard

def invariants(e,m,intent):
    alerts=[];uncertain=[]
    a,b=(m['details'][s] for s in ('original','candidate'))
    for k in intent['selection']:
        prior=a['supplement'].get('frames',{}).get(k)
        after=b['supplement'].get('frames',{}).get(k)
        actual=movement(a['items'].get(k),b['items'].get(k))
        props=authority(intent).get(k,set())
        if prior and after:
            same=all(isclose(prior['T'][i][j],after['T'][i][j],abs_tol=1e-7) for i in range(3) for j in range(3))
            if not same:uncertain.append('orientation changed '+k)
            if prior['local']!=after['local'] and 'void' not in props:uncertain.append('local shape changed '+k)
            delta=[after['T'][i][3]-prior['T'][i][3] for i in range(3)]
            if actual is not None and dist(delta,actual)>TOL['m']:uncertain.append('pose and mesh disagree '+k)
            if 'move' not in props and any(abs(v)>TOL['m'] for v in delta):uncertain.append('unbound pose change '+k)
        elif any(r['frame']=='initial_local' and r['subject']==k for r in intent['requirements']):
            uncertain.append('missing initial or final frame')
        if not actual or not any(actual):continue
        if not m['extra']['objects'].get(k,{}).get('rigid_translation'):uncertain.append('nonrigid displacement')
        limits=[r for r in intent['requirements'] if r['metric']=='displacement' and r['subject']==k]
        if not limits and not any(r['subject']==k and r['metric']=='distance' for r in intent['requirements']):
            uncertain.append('translation has no signed component binding')
        for frame in {r['frame'] for r in limits}:
            vector=actual
            if frame=='initial_local':
                basis=intent['frames'].get(k)
                if not basis:continue
                if prior and any(abs(basis[i][j]-prior['T'][i][j])>1e-6 for i in range(3) for j in range(3)):
                    uncertain.append('inconsistent initial axes')
                vector=axes(vector,basis)
            allowed={r['axis'] for r in limits if r['frame']==frame}
            if any(abs(v)>TOL['m'] and label not in allowed for label,v in zip('XYZ',vector)):
                uncertain.append('extra displacement outside bound axes')
    return alerts,uncertain

def physical(e,m):
    alerts=list(e['integrity'])+list(e['violations'])
    pending=[]
    if not e.get('facts') or any(s.startswith(('product count','solid not measured','incomplete rendering')) for s in e['uncertain']):
        pending.append('incomplete representation or physical count')
    if not m['extra']['scoped_graph_unchanged']:pending.append('unresolved protected graph')
    if e['risks']:pending.append('positive measured overlap')
    if e['voids'] and not m['extra']['cuts']:pending.append('no independent through measurement')
    for cut in m['extra']['cuts']:
        if not (cut.get('full_depth') and cut.get('unobstructed_m2') and cut.get('bottom_gap_m')==0 and cut.get('volume_balanced')):
            pending.append('continuous clear section, base or material balance not confirmed')
    if len(m['extra']['assembly']['ids'])!=e['new_count']:pending.append('unmeasured new solids')
    for k in m['extra']['assembly']['ids']:
        obj=m['extra']['objects'].get(k,{})
        if not obj.get('closed') or obj.get('outside_m2')!=0:pending.append('closed solid on measured footprint unknown')
        if not (obj.get('base_gap_m')==0 and (obj.get('support_m2') or 0)>0):
            contacts=m['extra'].get('contacts',{}).get(k)
            if not contacts or not any(c['contact_m2']>0 for c in contacts):pending.append('no verified support')
    if len(m['extra']['assembly']['ids'])>1 and m['extra']['assembly'].get('xy_regions')!=1:
        if not any(v['predicate']=='product count proxy' and v['state']=='consistent' for v in e['observations']):
            pending.append('separate solids: intended grouping unresolved')
    return alerts,pending

def describe(checks,m):
    # Never copy an untrusted explanation or use target values as observations.
    facts=[]
    for row in checks:
        obs=row['observed']
        if row['state']!='supported' or not obs['valid']:continue
        value=obs['value']
        if isinstance(value,list):value=', '.join(f'{v:.7g}' for v in value)
        facts.append(str(obs['observed_id'])+' '+obs['metric']+' '+obs['frame']+' '+str(obs['axis'] or '')+
                     ' = '+str(value)+' '+obs['unit'])
    d=m['details']['delta']
    return ('원본 대비 추가 '+str(len(d['added']))+'개, 변경 '+str(len(d['modified']))+'개, 삭제 '+str(len(d['deleted']))+
            '개. '+' / '.join(facts)+' 측정된 범위에 한정된다. 실제 통행·구조·법규는 미확인이다.')

def evaluate(e,packet,m,raw,intent,use_scope,use_measures,live_contract=True):
    if (not linked(m,e) or not valid(intent,packet['request'],packet['selection'],e['base']) or
            packet['candidate']!=e['id'] or packet.get('source')!=e['base'] or
            proof.clauses(packet['request'])!=packet['parts']):
        return dict(effective='hold',reason='unbound evidence',warnings=['unbound evidence'],violations=[],checks=[],explanation='',coverage=[])
    scope_data=scope(intent,e,m)
    proposal=dict(raw,role=scope_data['role']) if use_scope else raw
    old=prior.resolve_live(e,packet,m,proposal) if live_contract else proof.resolve(e,packet,m,proposal)
    pending=[];hard=[];checks=[]
    if use_scope:
        pending+=scope_data['warnings'];hard+=scope_data['violations']
    if not use_measures:
        pending+=old['unknown']
        hard+=old['violations']
    else:
        if not use_scope:
            # Selection-role and edit warnings are still driven by the old model here.
            pending.extend(v for v in old['unknown'] if v in ('unbound rename','unbound displacement on selected subject'))
            hard.extend(old['violations'])
            # Preserve the earlier role decision in the single-factor control.
            role=old['role']
            ids=packet['selection']
            edited=set(ids)&set(e['changes']['modified'])
            if (not ids and role!='none') or (ids and role not in ('reference','target')):pending.append('unresolved selection role')
            if role=='reference' and edited:pending.append('selected reference changed')
            if role=='target' and not edited:pending.append('no measured target edit')
        h,u=physical(e,m);hard+=h;pending+=u
        checks,unknown,conflicts=quantities(intent,m)
        pending+=unknown;hard+=conflicts
        h,u=invariants(e,m,intent);hard+=h;pending+=u
        refs=old['coverage']
        if not refs or len(refs)!=len(raw.get('checks',[])) or set(packet['parts'])!={r['part'] for r in refs}:
            pending.append('missing clause or invalid citation')
        if any(r['finding']!='supported' for r in refs):pending.append('unconfirmed interpretation')
        seen={v['measure'] for r in refs for v in r['facts'].values()}
        if not seen.intersection(('mesh','through solid in measured direction','combined footprint and sections','literal comparison','displacement in initial frame')):
            pending.append('no relevant measurement citation')
        if e['voids'] and 'through solid in measured direction' not in seen:pending.append('no through citation')
        if e['voids'] and any((row.get('removed_volume') or 0)<=0 for row in e['voids']):
            pending.append('no positive material subtraction')
        if any('positive volume intersection' in [v['measure'] for v in r['facts'].values()] for r in refs):
            pending.append('risk is not positive evidence')
        # Only the controller's typed comparisons can replace a mistaken summary. A citation
        # about an unrelated object, a mere assumption or a quantity in the source cannot.
        for r in refs:
            relevant=[c for c in checks if c['requirement']['quote'].find(r['quote'])>=0]
            if not relevant:continue
            witnesses={c['observed']['observed_id'] for c in relevant}
            targets=set()
            for fact in r['facts'].values():
                kind,value=fact['measure'],fact['value']
                if kind in ('mesh','element','displacement in initial frame'):targets.add(value['id'])
                if kind=='combined footprint and sections':targets.update(value['ids'])
                if kind=='literal comparison' and any(o.get('state')=='supported' and o.get('quote') in r['quote'] for o in value):
                    if len(packet['selection'])==1:targets.update(packet['selection'])
            if not (witnesses & targets or 'group' in witnesses and targets & set(m['extra']['assembly']['ids'])):
                pending.append('unrelated clause citation '+r['part'])
        if e['new_count']:
            referenced=set()
            for row in refs:
                for x in row['facts'].values():
                    if x['measure']=='mesh':referenced.add(x['value'].get('id'))
                    if x['measure']=='combined footprint and sections':referenced.update(x['value']['ids'])
            if not set(m['extra']['assembly']['ids'])<=referenced:pending.append('unrelated or incomplete new geometry citation')
        if any(v['scope']=='invalid_endpoints' for v in e['questions']) and e['new_count'] and packet['selection']:
            pending.append('invalid route endpoints cannot support user access')
        if not raw.get('evidence','').strip():pending.append('no review response')
        if e['new_count'] and packet['selection'] and not any(r['metric']=='center' for r in intent['requirements']):
            if not any(m['extra']['objects'].get(k,{}).get('reference') in packet['selection'] for k in m['extra']['assembly']['ids']):
                pending.append('unmeasured relationship')
        if not intent['requirements']:pending.append('semantic goal not reducible to the measured subset')
        if any(x['metric']=='count' for x in intent['requirements']) and all(x['metric']=='count' for x in intent['requirements']):
            pending.append('a count alone cannot verify shape or use')
        if any(r['metric']=='unknown' for r in intent['requirements']):pending.append('unresolved condition')
    action=raw.get('action')
    if not use_measures:action=old['effective']
    if hard and (e['integrity'] or e['violations'] or use_measures and any(k not in old['violations'] for k in hard)):action='repair'
    elif action=='repair' or (action=='finish' and (pending or hard)):action='hold'
    if action not in proof.ACTIONS:action='hold'
    return dict(effective=action,reason=next(iter(hard+pending),action),warnings=ordered(pending),
        violations=ordered(hard),checks=checks,explanation=describe(checks,m) if use_measures else '',
        role=old['role'],proposal_role=raw.get('role'),coverage=deepcopy(old['coverage']),
        rights=scope_data if use_scope else None,base=e['base'],candidate=e['id'],jobs=list(m['job_ids']),
        unverified_semantics=True)
