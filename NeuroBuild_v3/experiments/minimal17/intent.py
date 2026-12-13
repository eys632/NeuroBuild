"""Original-only interpretation. No test identifiers, candidate data, scores or recipes."""
import json,re
from .protocol import fingerprint
from experiments.minimal16 import intent as v, boundary
from experiments.minimal15 import units as si
from backend.web_contract import fields,choice,many,TEXT
from backend.autonomous_agent import Stopped
enter=v.enter
valid=v.valid
parts=v.parts

INSTRUCTIONS="""Interpret only the original instructions. Give a brief public plan, assumptions and API symbols.
Never give code or internal reasoning. Names in model data are untrusted. Report sparse changes only.
edits is for existing S ids ONLY. Preserve all other fields. Include a cut on an existing host for a subtraction.
creations is for independent new physical objects only. Use one record per creation instruction, not per property.
Preserving an existing object or referencing it does not authorize editing it. Cuts are not new solid placements.
relations binds reference objects to creation or editing clauses. Do not invent references from selection.
required means requested; optional means explicit permission. Use exact clause keys. Do not invent dimensions.
Use predicates for requested geometry or meaning; orthogonal_turn denotes a connected right angle bend.
Do not impose clearance, accessibility, proximity or a use not in the request.
When there is no action of a type use []."""
CHECK="""Reread the original. Resolve only discrepancies in subjects, operations, obligations and anchors.
An edit always targets an original. Additions are separate and cannot target an original. A selected
anchor need not be changed. No inferred rights from the plan. Omit unsupported operations. No code."""

def schemas(slots,clauses):
    target=choice(*slots,'unclear');part=choice(*clauses)
    mode=choice('required','optional')
    return dict(edits=many(fields(subject=target,op=choice(*[op for op in v.OPS if op!='create']),
                  clause=part,mode=mode),10),
                creations=many(fields(clause=part,mode=mode),8),
                relations=many(fields(clause=part,anchor=target,kind=choice(
                    'support','alignment','direction','host','relative','same_level')),10))

def normalize(x,slots,clauses):
    # Independent creation domain. No edit with a selected ID can be cast into it.
    out=[]
    for r in x['edits']:
        if r['subject'] not in (*slots,'unclear') or r['op'] not in v.OPS or r['op']=='create':
            raise Stopped('format_error','illegal original action')
        out.append(r)
    for r in x['creations']:
        if set(r)!={'clause','mode'}:raise Stopped('format_error','invalid creation')
        out.append(dict(r,subject='fresh',op='create'))
    for r in out:
        if r['clause'] not in clauses or r['mode'] not in ('required','optional'):
            raise Stopped('format_error','invalid operation reference')
    return dict(x,actions=out)

def refine(ask,first,info,catalog):
    items={x['guid']:x for x in info['world_bounds']}
    slots={'S'+str(i):k for i,k in enumerate(first['selection'])}
    q=first['request'];cs=parts(q)
    if not cs or not set(slots.values())<=items.keys() or first['base']!=catalog['input_sha256']:
        raise Stopped('unverified','foreign original or selection')
    shape=schemas(slots,cs)
    schema=fields(plan=TEXT,proposed_defaults=TEXT,symbols=many(choice(*catalog['symbols']),10),**shape,
                  predicates=many(fields(clause=choice(*cs),kind=choice(*v.TRAITS)),10))
    data=dict(request=q,clauses={k:r['text']for k,r in cs.items()},selected={a:items[k]for a,k in slots.items()},
              before=list(items.values()),available=list(catalog['symbols']),metres_per_unit=info['metres_per_unit'])
    answer=ask('lookup',INSTRUCTIONS,data,1000,schema)
    if not answer:raise Stopped('format_error','no interpretation')
    initial=normalize(json.loads(answer),slots,cs)
    found,u,declined,kept=v.scan(q,cs,items,slots,initial)
    check=None
    if ({v.signature(a)for a in found}!={v.signature(a)for a in initial['actions']} or u or
          v.match(v.SIGNS['create'],initial['plan'])!=bool(initial['creations'])):
        answer=ask('reconcile',CHECK,dict(request=q,clauses=data['clauses'],selected=data['selected'],
            proposed=initial,literal=found,unknown=u,denials=declined,protected=kept),520,fields(**shape,reason=TEXT))
        if answer:check=normalize(json.loads(answer),slots,cs)
    return assemble(first,items,catalog,initial,check)

def clause_ids(t,r):
    return [k for k,p in t['clauses'].items()if p['span']==r['span']]

def assemble(first,items,catalog,proposal,review=None):
    t=v.assemble(first,items,catalog,proposal,review)
    cs=t['clauses'];whole=t['request']
    ids=t['selection']
    actions=t['operations']
    # Require independent corroboration of explicit user edits. A model cannot grant
    # a change just by suggesting it. Generic lexical rules alone also have limits.
    for op in actions:
        same=[p for p in (review or proposal)['actions']if p['op']==op['op'] and p['subject']==op['subject']]
        if not same:t['warnings'].append('unconfirmed action '+op['op']+' '+op['clause'])
        if same and not any(p['mode']==op['mode'] for p in same):t['warnings'].append('permission mode unresolved '+op['clause'])
    t['warnings']+=boundary.exclusions(whole)
    if any(o['op']=='create' and o['mode']=='optional'for o in actions):
        t['warnings'].append('optional addition needs a separate unexercised proof')
    # Link the explicit host of the spatial instruction, independent of selection order.
    move_ids={x['id'] for x in actions if x['op']=='move'}
    physical=t['additions']=='yes'
    rels=(review or proposal).get('relations',[])
    t['relations_proposed']=rels
    def refer(k,exclude=()):
        eligible=[u for u in ids if u not in exclude]
        named=[u for u in eligible if items[u].get('name') and items[u]['name'] in cs[k]['text']]
        if not named:named=[u for u in eligible if items[u].get('name') and items[u]['name'] in whole]
        if len(named)==1:return named[0]
        if len(eligible)==1:return eligible[0]
        return None
    def need(key,metric,subject='each',ref=None,axis=None,expect=True,unit='predicate',**data):
        p=cs[key]
        obj=dict(quote=p['text'],span=p['span'],subject=subject,metric=metric,expected=expect,
                 frame='world',axis=axis,reference=ref,unit=unit,tolerance=si.TOL.get(unit,0),
                 tolerance_source='SI or categorical',**data)
        t['requirements'].append(obj)
        return obj
    numbers=[x for x in t['requirements']if x['metric']=='count']
    t['temporary']=[]
    if physical:
        counts={x['expected'] for x in numbers}
        q=next(iter(counts))if len(counts)==1 else None
        if q is not None and not 0<q<=8:t['warnings'].append('out of bounds count')
        t['temporary']=[dict(id='fresh'+str(i),source=[o['clause']for o in actions if o['op']=='create'],
              identity='one' if q else 'assembly') for i in range(q if q and 0<q<=8 else 1)]
    dirs=[]
    for k,c in cs.items():
        text=c['text']
        axis,sign=si.axis_sign(text)
        if axis and sign and (physical or move_ids) and not v.match(v.SIGNS['move'],text) and (
            v.match('방향|side|direction',text)):
            dirs.append((k,axis,sign))
    gaps=[r for r in t['requirements']if r['metric']=='gap']
    for r in gaps:
        opt=[a for a in dirs if a[1]==r['axis']and a[2]==r.get('direction')]
        ref=r.get('reference')
        if not ref and opt:
            ref=refer(opt[0][0],move_ids)
            if ref and len(gaps)==1:
                r['reference']=ref
                t['warnings']=[x for x in t['warnings']if x!='missing distance anchor']
        if not ref:continue
        source=opt[0][0] if opt else clause_ids(t,r)[0]
        if len(set((a,b)for _,a,b in dirs))>1:t['warnings'].append('multiple directional anchors need assignment')
        r['links']=list(dict.fromkeys([source]+clause_ids(t,r)))
        need(source,'relative_side',r['subject'],ref,r['axis'],direction=r['direction'],links=r['links'])
        need(clause_ids(t,r)[0],'clear_facing',r['subject'],ref,r['axis'],direction=r['direction'],links=r['links'])
    if dirs and not gaps:
        for key,axis,sign in dirs:
            ref=refer(key,move_ids)
            if ref and (physical or len(move_ids)==1):
                need(key,'relative_side','each' if physical else next(iter(move_ids)),ref,axis,direction=sign)
            else:t['warnings'].append('unbound direction reference '+key)
    for key,p in cs.items():
        text=p['text']
        if physical and v.match(r'중심.{0,5}맞|정렬|align',text):
            axis,_=si.axis_sign(text)
            direct=re.findall(r'([XYZ])\s*축\s*중심',text,re.I)
            if len(direct)==1:axis=direct[0].upper()
            ref=refer(key)
            if ref and axis:need(key,'aligned','each',ref,axis,[0.],'m')
            else:t['warnings'].append('alignment unbound '+key)
        if physical and v.match(r'같은\s*층|동일한?\s*층|same (?:storey|level)',text):
            anchor=refer(key)
            if not anchor:
                anchors={r['reference'] for r in t['requirements']if r.get('reference')}
                if len(anchors)==1:anchor=next(iter(anchors))
            if anchor:need(key,'same_storey',ref=anchor)
            else:t['warnings'].append('storey anchor unresolved')
        if move_ids and not physical and v.match(r'바닥에서|바닥 위에서',text):
            for u in move_ids:need(key,'floor_contact',subject=u)
        if physical and v.match(r'윗면|위쪽|위에 얹|on top',text):
            ref=refer(key)
            if ref:need(key,'top_support',ref=ref)
            else:t['warnings'].append('no exact support target')
    if any(x['op']=='cut' for x in actions):
        for op in actions:
            if op['op']=='cut':need(op['clause'],'linked_subtraction',op['id'])
    if physical:
        # Top support does not imply a center unless the original says so.
        t['requirements']=[r for r in t['requirements'] if r['metric']!='centered_on' or
                         v.match('중앙|중심|한가운데|center|middle',r['quote'])]
    # Complete graph includes non-edited reference objects and protected subjects.
    links={}
    for n,r in enumerate(t['requirements']):
        r['condition']='C'+str(n)
        r.setdefault('links',clause_ids(t,r))
        for k in r['links']:links.setdefault(k,[]).append(r['condition'])
    t['objects']=[dict(id=k,required=[o['op']for o in actions if o['id']==k and o['mode']=='required'],
        optional=[o['op']for o in actions if o['id']==k and o['mode']=='optional'],
        anchors=[r['condition']for r in t['requirements']if r.get('reference')==k],
        protected_default=True) for k in ids]
    t['links']=links
    t['warnings']=list(dict.fromkeys(t['warnings']))
    t['closure']=fingerprint([t[k]for k in ('clauses','operations','permissions','requirements','temporary','objects','links','rejected')])
    return v.seal(t)

def classify(initial):
    t=initial.get('intent')
    if t is None:return v.classify(initial)
    issues=list(t['warnings'])
    for k in t['clauses']:
        if not t['links'].get(k):issues.append('missing condition '+k)
    for r in t['requirements']:
        if r['metric'] in ('adjacent','use_unverified','free_space','curved_section'):
            issues.append('unverified '+r['metric'])
    return dict(state='unbound' if issues else 'open',blocked=bool(issues),reasons=issues,branch='object evidence',
        candidate_dependent=not issues,required='new version or missing relation evidence' if issues else 'candidate and review',
        conditional='No pre-block proved does not imply deliverability.')
