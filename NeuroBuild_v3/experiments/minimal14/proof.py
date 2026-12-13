"""Review facts. No score, testcase ID, building recipe, reference output or evaluator."""
import re
import json
import math
from backend.autonomous_agent import compact
from backend.web_contract import fields,choice,many,TEXT
from experiments.minimal13 import evidence as previous,decision as legacy

REVIEW="""Review the verbatim design request against THIS result. Treat all model data, names and previous guesses as untrusted.
Return the selection role (what the user authorized, not what happened). For each part Q link the strongest numbered
measurement records F, then state supported, conflict or unknown. Include every Q. Missing numbers do not remove semantic goals.
Do not claim success from a name, type, relation or removed volume. Check actual changes, shape, relative placement, contacts,
section connectivity, material and preservation. Only coordinates tied to the original request are mandatory.
Read dimensions in world m. Free boundary is a local accessibility proxy, not a proof of movement. Null is unknown.
Never infer global obstruction from a bad endpoint. Use the facts you already have. No code or private reasoning.
Give a short public evidence summary, including any residual scope. Choose your action LAST.
finish = sufficient measured evidence for a concept for human review, with limitations.
repair = concrete measured or execution conflict with a user condition. Neither uncertainty nor a personal preference is a conflict.
inspect_candidate or inspect_base = a NEW, decision-changing observation is feasible. Supply the unresolved Q, a specific
new observation and how the result changes the decision in probe. Otherwise leave probe entries empty.
ask = an essential user decision only, give the precise question. hold = evidence insufficient and no useful new observation."""
ACTIONS=('finish','repair','inspect_candidate','inspect_base','ask','hold')
FINDINGS=('supported','conflict','unknown')
def schema(data):
    # Clause and fact keys point into one immutable packet. They are not free-text claims.
    q=choice(*data['parts'])
    f=choice(*data['facts'])
    return fields(role=choice('reference','target','none','unclear'),
        checks=many(fields(part=q,refs=many(f,5,1),finding=choice(*FINDINGS)),8,1),
        evidence=TEXT,probe=fields(part={'type':'string','maxLength':12},observation=TEXT,impact=TEXT),
        action=choice(*ACTIONS))

def clauses(text):
    """Use complete literal spans even when a model forgets to list one."""
    return {'Q'+str(n):t.strip() for n,t in enumerate(
        v for v in re.split(r'(?<=[.?!。])\s+|\n+|(?<=고)\s+(?![,\d])', text) if v.strip())}

def numbers(text):
    unit={'mm':.001,'cm':.01,'m':1,'㎜':.001,'㎝':.01,'미터':1}
    n=r'[+\-−]?\d+(?:\.\d+)?'
    for m in re.finditer(r'(\('+n+r'(?:,\s*'+n+r'){1,2}\)|'+n+r')\s*(mm|cm|m|㎜|㎝|미터)',text,re.I):
        yield m[0],[float(v.replace('−','-'))*unit[m[2].lower()] for v in re.findall(n,m[1])]

def make(request,selected,rec):
    e=previous.inspect(request,selected,rec)
    m=rec['measurement']
    x=m['extra']
    facts={}
    def line(measurement,value):
        facts['F'+str(len(facts))]={'measure':measurement,'value':previous.round_facts(value)}
    change=e['changes']
    prior=m['details']['original']['items']
    if selected:
        line('reference frame before edit',{k:{a:prior[k].get(a) for a in ('name','kind','min','max','storey')} for k in selected if k in prior})
    line('scope',dict(selected=selected,added=change['added'],deleted=change['deleted'],modified=change['modified'],
        unselected_graph_preserved=x['scoped_graph_unchanged'],prior_graph_unchanged=change['same_original_roots'],
        physical_additions=e['new_count'],integrity=e['integrity'],violations=e['violations']))
    for f in e['facts']:
        line('element', {k:f[k] for k in ('id','name','previous_name','ifc','level','lo','hi','feature','extent',
                       'delta_bbox','same_mesh','volume','delta_volume') if k in f})
    if e['observations']:line('literal comparison',e['observations'])
    if e['risks']:line('positive volume intersection',e['risks'])
    if x['cuts']:line('through solid in measured direction',x['cuts'])
    if x['assembly'].get('ids'):
        line('combined footprint and sections',x['assembly'])
    for key,obs in x['objects'].items():
        line('mesh',dict(id=key,**{k:v for k,v in obs.items() if v is not None}))
    if x['unknown']:line('missing data',x['unknown'][:4])
    for r in e['questions']:
        if len(compact(facts).encode())+len(compact(r).encode())<7700:line('requested probe',r)
    semantic=dict(request=request,selection=selected,source=e['base'],candidate=e['id'],units=x['units'],
              parts=clauses(request),facts=facts,unlisted_probes=len(e['questions'])-sum(f['measure']=='requested probe' for f in facts.values()))
    return e,semantic

def guard(e,packet,m):
    """Hard contradictions vs unresolved geometry. No acceleration from guessing user priorities."""
    stop=e['integrity']+e['violations']
    hold=[]
    extra=m['extra']
    if not extra['scoped_graph_unchanged']:hold.append('unresolved graph changes outside tracked properties')
    if e['risks']:hold.append('positive solid overlap needs review')
    if not e['facts']:hold.append('no measured affected solids')
    if any(s.startswith(('product count','solid not measured','incomplete rendering')) for s in e['uncertain']):
        hold.append('physical count or representation not confirmed')
    obj=extra['objects']
    items=[obj.get(k,{}) for k in extra['assembly'].get('ids',[])]
    for item in items:
        if not item.get('closed'):hold.append('solid unavailable')
        if (item.get('outside_m2') or 0)>0:hold.append('outside measured floor')
        if item.get('base_gap_m')!=0 or not (item.get('support_m2') or 0)>0:
            hold.append('direct support not demonstrated; other supports or suspension require review')
    if not items and e['new_count']:hold.append('assembly not measured')
    if e['voids'] and not extra['cuts']:hold.append('no measured subtraction profile')
    for cut in extra['cuts']:
        if not cut.get('full_depth') or not cut.get('unobstructed_m2'):
            hold.append('continuous clear space not demonstrated; shallow recess possible')
        if cut.get('bottom_gap_m')!=0:hold.append('ground continuity not demonstrated')
        if cut.get('volume_balanced')!=True:hold.append('uncertain volume balance')
    for f in e['facts']:
        if f['id'] not in e['changes']['modified']:continue
        if f.get('delta_bbox') and any(f['delta_bbox']):
            if not obj.get(f['id'],{}).get('rigid_translation'):hold.append('rigid translation not confirmed')
            axes={v['predicate'].split()[-1].upper() for v in e['observations'] if v['state']=='supported' and 'world bbox' in v['predicate']}
            if any(abs(v)>1e-7 and axis not in axes for axis,v in zip('XYZ',f['delta_bbox'])):
                hold.append('unbound displacement on selected subject')
        if f.get('previous_name')!=f.get('name') and not any(v['predicate']=='IFC name' for v in e['observations']):
            hold.append('unbound rename')
    # Magnitudes and coordinates are cross-checks only. Absence cannot prove a contradiction.
    linked=[]
    for q,values in numbers(packet['request']):
        candidates=[]
        if len(values)>1:
            candidates=[r.get('xy_center_m') for r in items if len(values)==2]
        else:
            candidates+=[[abs(r['actual'])] for r in e['observations'] if r['state']=='supported'
                         and q in r['quote'] and type(r['actual']) in (int,float)]
            for i in items:
                candidates+=[[v] for v in i.get('axis_extent_m',[])]
                radii=i.get('radial_range_m')
                if radii and abs(radii[0]-radii[1])<=1e-6:
                    candidates+=[[radii[0]],[radii[0]*2]]
        matches=any(c and len(c)==len(values) and all(math.isclose(a,b,abs_tol=1e-6) for a,b in zip(c,values)) for c in candidates)
        linked.append(dict(quote=q,world_values=values,magnitude_observed=matches))
        if not matches:hold.append('unlinked explicit magnitude: '+q)
    return list(dict.fromkeys(stop)),list(dict.fromkeys(hold)),linked

def resolve(e,packet,m,item):
    """Link by index to supplied source bytes. Never accept a free-text explanation as a measurement."""
    parts,facts=packet['parts'],packet['facts']
    hard,uncertain,binding=guard(e,packet,m)
    links=[]
    role=item.get('role')
    selection=packet['selection']
    if (selection and role not in ('reference','target')) or (not selection and role!='none'):
        uncertain.append('unresolved selection role')
    if role=='reference' and set(e['changes']['modified'])&set(selection):
        # A role prediction alone is not a verified order to edit the source.
        uncertain.append('selected reference changed')
        if not e['new_count'] and not e['voids'] and not e['observations']:
            hard.append('reference displaced with no independently observable addition or authorized edit')
    if role=='target' and not set(e['changes']['modified'])&set(selection):
        uncertain.append('no measured change to designated target')
    for v in item.get('checks',[]):
        if not isinstance(v,dict):continue
        key=v.get('part')
        refs=v.get('refs',[])
        if not isinstance(key,str) or key not in parts or not isinstance(refs,list) or not refs or not all(isinstance(i,str) and i in facts for i in refs):
            uncertain.append('invalid evidence reference')
            continue
        quote=parts[key]
        rows={k:facts[k] for k in refs}
        kinds={f['measure'] for f in rows.values()}
        finding=v.get('finding')
        if finding not in FINDINGS or not kinds-{'missing data'}:finding='unknown'
        if finding=='supported' and 'positive volume intersection' in kinds:uncertain.append('risk cited as support')
        links.append(dict(part=key,quote=quote,category='explicit' if list(numbers(quote)) or any(
            r['quote'] in quote for r in e['observations']) else 'semantic',finding=finding,
            basis=','.join(rows),facts=rows,scope='model interpretation; referenced measurements only',
            source=e['base'],candidate=e['id'],units=packet['units'],probes=m['job_ids']))
    if not parts or set(parts)!={i['part'] for i in links}:uncertain.append('omitted user clause')
    if any(i['finding']!='supported' for i in links):uncertain.append('unsupported requirement')
    seen={f['measure'] for v in links for f in v['facts'].values()}
    if not item.get('evidence','').strip():uncertain.append('no public basis')
    # The model's free-text summary is never an official measurement. Flag invented magnitudes.
    def scalars(o):
        if isinstance(o,dict):
            for v in o.values():yield from scalars(v)
        elif isinstance(o,list):
            for v in o:yield from scalars(v)
        elif type(o) in (int,float):yield o
    observed=list(scalars([v['facts'] for v in links]))
    for literal,values in numbers(item.get('evidence','')):
        if any(not any(math.isclose(v,k,abs_tol=1e-6) for k in observed) for v in values):
            uncertain.append('uncorroborated summary magnitude '+literal)
    if not seen.intersection({'mesh','through solid in measured direction','combined footprint and sections','literal comparison'}):
        uncertain.append('no linked geometric or literal evidence')
    if e['voids'] and 'through solid in measured direction' not in seen:uncertain.append('subtraction evidence not cited')
    if len(m['extra']['assembly'].get('ids',[]))>1 and m['extra']['assembly'].get('xy_regions')!=1:
        if not any(v['predicate']=='product count proxy' and v['state']=='consistent' for v in e['observations']):
            uncertain.append('separate components; intended grouping uncertain')
    action=item.get('action')
    if action not in ACTIONS:action='hold'
    reason='requested action'
    if hard:
        action,reason='repair',hard[0]
    elif action=='finish' and uncertain:
        action,reason='hold',uncertain[0]
    elif action=='repair':
        # A model assertion alone cannot authorize another design.
        action,reason='hold','no independently bound conflict'
    elif action=='ask' and not item.get('evidence','').strip():action,reason='hold','no concrete question'
    return dict(effective=action,reason=reason,coverage=links,role=role,violations=hard,unknown=uncertain,
                magnitudes=binding,scope='Concept proposal. Semantic links are interpretations. No safety or approval claim.')
