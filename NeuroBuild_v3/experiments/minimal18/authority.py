"""Separate post-seal original-vs-candidate audit. No design or online policy imports."""
import base64
import json
import zlib
from collections import Counter
from .protocol import LAB, ROOT, HERE, digest, fingerprint, read, write, ready, vm
from experiments.minimal15.transfer import TABLE as T, BENCH as B, WALL as W

OUT=LAB/'authority'
# Offline, manually transcribed authorizations. Units m, 'local' refers to the initial frame.
# This cross-check is independent of any proposal or automatic parsing of the Korean text.
RENAME={
    '4':(B,'South01'), 'N1':(T,'Archive'), 'N2':(B,'Archive'),
    'D1':(T,'Draft'), 'D2':(T,'Draft'), 'E3':(T,'Display'), 'E4':(B,'Display'),
    'F1':(B,'EastWing'), 'F2':(T,'EastWing')}
SHIFT={
    '4':(B,[0,-.65,0]), 'N3':(T,[0,-.28,0]), 'N4':(T,[0,-.28,0]),
    'N5':(T,[.3,0,0]), 'N6':(T,[.3,0,0]), 'N7':(B,None), 'N8':(B,None),
    'D1':(T,[.24,0,0]), 'D2':(T,[.24,0,0]),
    'E3':(B,[0,-.36,0]), 'E4':(T,[0,-.36,0]),
    'F1':(B,[0,.42,0]), 'F2':(T,[0,.42,0]), 'F5':(T,[-.55,0,0]),
    'F6':(T,[-.55,0,0]), 'F7':(B,[.30,0,0]), 'F8':(B,[.30,0,0])}
COUNT={
    '1':None,'2':None,'5':2,'N5':1,'N6':1,'D3':2,'D4':2,'D5':1,'D6':1,
    'E1':1,'E2':1,'E5':2,'E6':2,'F3':2,'F4':2,'F7':1,'F8':1,'F9':2,'F10':2,'F11':1,'F12':1}
LOCAL={'N4','D1','F5'}


def require(ok,reason):
    if not ok:raise ValueError(reason)


def reference(case,request,selection,registration):
    k=str(case)
    require(k in set(RENAME)|set(SHIFT)|set(COUNT)|{'3'},'unknown independent request')
    allowed={};names={};moves={}
    if k in SHIFT:
        uid,value=SHIFT[k]
        allowed[uid]=['move']
        moves[uid]=dict(frame='initial_local' if k in LOCAL else 'world',vector=value)
    if k in RENAME:
        uid,value=RENAME[k]
        require(value in request,'unbound required name')
        allowed.setdefault(uid,[]).append('name')
        names[uid]=value
    if k=='3':allowed[W]=['void']
    require(len(set(selection))==len(selection) and set(allowed)<=set(selection),'missing authorized target')
    require(allowed==registration['allowed'] and bool(k in COUNT or k=='3')==registration['new'],
            'independent authorization differs from registered source')
    return dict(allowed=allowed,protected_selected=sorted(set(selection)-set(allowed)),names=names,moves=moves,
                host=W if k=='3' else None,physical_count=COUNT.get(k,0),
                deny_other_prior_fields=True,request_sha256=digest(request.encode('utf8')))


# This literal is only linked into the unprivileged, networkless guest.
GUEST=r"""
from pathlib import Path
import zlib,base64,ifcopenshell.util.element as element
payload=json.loads(zlib.decompress(base64.b64decode(spec)))
rule=payload['authority']
raw=Path('/job/input.ifc').read_bytes()
source=base64.b64decode(payload['source'])
assert sha256(source).hexdigest()==payload['source_id'] and sha256(raw).hexdigest()==payload['candidate_id']
origin='/work/authority-original.ifc'
Path(origin).write_bytes(source)
old=ifcopenshell.open(origin,readonly=True)
new=ifcopenshell.open('/job/input.ifc',readonly=True)
A={p.GlobalId:p for p in old.by_type('IfcRoot')}
Z={p.GlobalId:p for p in new.by_type('IfcRoot')}
a_ids,z_ids=set(A),set(Z)
extra=z_ids-a_ids
miss=a_ids-z_ids
assert len(Z)<=256 and len(A)<=256
eps=1e-7
mask={k:dict(delta=[1 if 'move'in edits else 0,0,0],rotation_deg=0,
             **({'name':True} if 'name'in edits else {}))for k,edits in rule['allowed'].items()}
before=protected_graph(old,set(),mask)
after=protected_graph(new,extra,mask)
changed=sorted(k for k in before['roots'] if before['roots'][k]!=after['roots'].get(k))
problems=[];unknown=[];missing=[];fields={};edits={};links=[];solids=[];features=[]
if old.schema!=new.schema or unit.calculate_unit_scale(old)!=unit.calculate_unit_scale(new):
    problems.append('schema or units')
if miss:problems.append('removed roots')
if changed:problems.append('prior attributes outside grants')
if before['resources']!=after['resources']:problems.append('inverse resources')
for k in sorted(a_ids&z_ids):
    a,b=A[k],Z[k]
    if a.is_a()!=b.is_a():
        problems.append('changed IFC class '+k)
        continue
    if not a.is_a('IfcElement'):continue
    permitted=set(rule['allowed'].get(k,[]))
    found=[]
    rec=dict(kind=a.is_a(),name=[a.Name,b.Name])
    if a.Name!=b.Name:found.append('name')
    if 'name'in permitted and rule['names'][k]!=b.Name:missing.append('required name '+k)
    if not a.Representation or not b.Representation:
        unknown.append('unmeasured protected body '+k)
        continue
    p,la=pose_and_vertices(a,unit.calculate_unit_scale(old))
    q,lb=pose_and_vertices(b,unit.calculate_unit_scale(new))
    rot=not near(p[:3,:3],q[:3,:3],eps)
    if rot:found.append('rotation')
    d=q[:3,3]-p[:3,3]
    if not near(d,[0.,0.,0.],eps):found.append('move')
    rec.update(world_delta=rounded(d),rotation_changed=rot,local_body_equal=la==lb)
    if 'move'in permitted:
        r=rule['moves'][k]
        vector=p[:3,:3].T@d if r['frame']=='initial_local' else d
        rec.update(frame=r['frame'],delta=rounded(vector))
        if r['vector'] is not None and not near(vector,r['vector'],1e-4):missing.append('wrong displacement '+k)
        if r['vector'] is None and abs(vector[2])>eps:problems.append('unrequested vertical move '+k)
    if la!=lb:
        if rule['host']==k:
            removed=Mesh(a).volume-Mesh(b).volume
            rec['removed_m3']=removed
            if removed>1e-7:found.append('void')
            else:problems.append('no positive host subtraction')
        else:found.append('geometry')
    for field in sorted(set(found)-permitted):problems.append('unauthorized '+field+' '+k)
    for field in sorted(permitted-set(found)):missing.append('missing '+field+' '+k)
    if permitted or found or k in changed:
        fields[k]=found
        edits[k]=rec

seen=set();voids=[]
for k in sorted(extra):
    obj=Z[k]
    if obj.is_a('IfcElement'):
        level=element.get_container(obj)
        row=dict(id=k,kind=obj.is_a(),name=obj.Name,represented=bool(obj.Representation),
                 storey=level.GlobalId if level else None)
        if obj.is_a('IfcFeatureElement'):
            features.append(row)
        else:
            solids.append(row)
            if not level or level.GlobalId not in A or not level.is_a('IfcBuildingStorey'):
                unknown.append('unverified containment '+k)
        if not obj.Representation:unknown.append('missing representation '+k)
    elif obj.is_a('IfcRelationship'):
        target={x.GlobalId for x in new.traverse(obj,max_levels=1) if x.is_a('IfcRoot') and x!=obj}
        seen|=target
        prior=target&a_ids
        row=dict(id=k,kind=obj.is_a(),prior=sorted(prior),added=sorted(target&extra))
        links.append(row)
        if obj.is_a('IfcRelContainedInSpatialStructure'):
            allowed=(obj.RelatingStructure.is_a('IfcBuildingStorey') and
                     prior=={obj.RelatingStructure.GlobalId} and all(x.GlobalId in extra for x in obj.RelatedElements))
        elif obj.is_a('IfcRelVoidsElement'):
            v=[obj.RelatingBuildingElement.GlobalId,obj.RelatedOpeningElement.GlobalId]
            voids.append(v)
            allowed=rule['host']==v[0] and v[1] in extra and obj.RelatedOpeningElement.is_a('IfcOpeningElement')
        elif obj.is_a() in ('IfcRelDefinesByProperties','IfcRelDefinesByType','IfcRelAssignsToGroup'):
            allowed=not prior and bool(target)
        else:
            allowed=not prior
            if allowed:unknown.append('unclassified extra-only relationship '+k)
        if not allowed:problems.append('unauthorized relationship '+k)
    elif not (obj.is_a('IfcTypeObject') or obj.is_a('IfcPropertySetDefinition') or obj.is_a('IfcGroup')):
        unknown.append('unclassified new root '+k)
for k in sorted(extra-seen):
    if not (Z[k].is_a('IfcElement') or Z[k].is_a('IfcRelationship')):
        unknown.append('unlinked new metadata '+k)
if rule['host']:
    if len(voids)!=1 or len(features)!=1 or voids[0]!=[rule['host'],features[0]['id']]:
        missing.append('one linked opening on authorized host')
elif features or voids:problems.append('unrequested feature')
if not rule['host'] and rule['physical_count']==0 and extra:problems.append('unauthorized new root')
if rule['physical_count'] is None:
    if not solids:missing.append('no added body')
elif len(solids)>rule['physical_count']:problems.append('excess added bodies')
elif len(solids)<rule['physical_count']:missing.append('too few added bodies')
result=dict(source=payload['source_id'],candidate=payload['candidate_id'],policy=payload['rule_hash'],
            forbidden=problems,unmet=missing,unknown=unknown,
            observed=dict(prior_root_count=len(A),removed=sorted(miss),edits=edits,fields=fields,
            physical=solids,features=features,links=links,voids=voids,
            unmasked_changes=changed,graph=[before['digest'],after['digest']],
            extra_roots={k:Z[k].is_a()for k in sorted(extra)}))
print(json.dumps(result,allow_nan=False,separators=(',',':')))
Path('/work/candidate.ifc').write_bytes(raw)
"""


def program(raw,candidate,rule):
    src=(ROOT/'backend/quality_probes/open_delta.py').read_text('utf8').split('def target_before(',1)[0]
    old='return fingerprint((roots, resources))'
    require(src.count(old)==1,'changed graph observer')
    src=src.replace(old,'return dict(roots=roots, resources=fingerprint(resources),digest=fingerprint((roots, resources)))')
    data=dict(source_id=digest(raw),candidate_id=digest(candidate),authority=rule,
              source=base64.b64encode(raw).decode(),rule_hash=fingerprint(rule))
    payload=base64.b64encode(zlib.compress(json.dumps(data,allow_nan=False).encode(),9)).decode()
    return src+'\nspec='+repr(payload)+'\n'+GUEST


def uncertain(message):
    return dict(state='unverified',reasons=[message],observed={},forbidden=[],unmet=[],unknown=[message],
                job_id=None,duration_ms=0)


def check(row,original,candidate,rule):
    require((row['source'],row['candidate'],row['policy'])==(original,candidate,fingerprint(rule)),
            'wrong original, candidate or pre-registered rule')
    require(isinstance(row['observed'],dict) and all(isinstance(row[f],list) and
            all(isinstance(x,str) and x for x in row[f])for f in ('forbidden','unknown','unmet')),
            'invalid authority row')
    if not row['observed']:return uncertain('no original comparison')
    state='fail' if row['forbidden'] or row['unmet'] else ('unverified' if row['unknown'] else 'pass')
    return dict(row,state=state,reasons=row['forbidden']+row['unmet']+row['unknown'])


def audit(raw,candidate,rule):
    src=program(raw,candidate,rule)
    identifier=digest(src.encode('utf8'))
    path=OUT/'witness'/(identifier+'.json')
    if len(src.encode('utf8'))>vm.MAX_CODE:return uncertain('guest input budget')
    if not path.exists():
        ready()
        r=vm.run_code(src,candidate)
        uid=r['job_id']
        ready()
        write(OUT/'jobs'/(uid+'.json'),r)
        meta=dict(program_sha256=identifier,job_id=uid,duration_ms=r['duration_ms'])
        if r['status']!='succeeded' or r['verification']['status']!='passed' or r['resource_violation']:
            write(path,dict(**meta,failure='independent VM authority comparison failed'))
        else:
            require(vm.read_artifact(uid,'candidate.ifc')==candidate,'authority probe changed candidate')
            write(path,dict(**meta,proof=json.loads(r['stdout'])))
    item=read(path)
    require(item['program_sha256']==identifier,'unbound authority program')
    run=read(OUT/'jobs'/(item['job_id']+'.json'))
    require(run['duration_ms']==item['duration_ms'] and run['job_id']==item['job_id'],'unbound guest execution')
    if 'failure'in item:return {**uncertain(item['failure']),**item}
    require(run['status']=='succeeded' and run['verification']['status']=='passed' and not run['resource_violation']
            and json.loads(run['stdout'])==item['proof'],'unverified guest evidence')
    return dict(check(item['proof'],digest(raw),digest(candidate),rule),**{k:v for k,v in item.items() if k!='proof'})


def analyze(case,key,original,request,selection,rule,attempts,choice):
    output=[]
    for rec in attempts:
        n,sha=rec['attempt'],rec.get('candidate_sha256')
        normal=bool(choice['normal'] and n==choice['selected'])
        if normal:require(bool(sha) and sha==choice['candidate_id'],'normal without matching artifact')
        if sha:
            raw=(LAB/'views'/f'{key}-{n}'/'candidate.ifc').read_bytes()
            require(digest(raw)==sha,'candidate bytes changed')
            row=audit(original,raw,rule)
        else:row=uncertain('no IFC')
        output.append(dict(attempt=n,candidate_sha256=sha,normal=normal,selected=choice['selected']==n,**row))
    require(sum(t['normal']for t in output)==int(choice['normal']),'missing or duplicate delivery')
    return dict(case=case,key=key,source=digest(original),request=request,selection=selection,rule=rule,attempts=output)


def run():
    from .evaluate import protocol,subject
    frozen=protocol()
    source=LAB/'transfer/inputs.json'
    jobs={j['key']:j for j in read(source)['jobs']}
    truth=read(LAB/'transfer/truth.json')
    registered=(HERE/'authority.py').relative_to(ROOT).as_posix()
    require(frozen['sources'][registered]==digest((ROOT/registered).read_bytes()),'authority version not registered')
    # Verify all trial inputs, model calls, choices and candidate bytes before reading any outcomes.
    refs=[subject(LAB,item,frozen) for item in frozen['order']]
    ready()
    made=[]
    for item,(_,log,choice)in zip(frozen['order'],refs,strict=True):
        case,key=item['case'],item['key']
        source=LAB/'base.ifc' if type(case) is int else LAB/'transfer'/jobs[case]['filename']
        raw=source.read_bytes()
        require(digest(raw)==log['input_sha256'],'source mismatch')
        request,selection=log['request'],log['selected_ids']
        rule=reference(case,request,selection,truth[str(case)])
        result=analyze(case,key,raw,request,selection,rule,log['attempts'],choice)
        result.update(arm=item['arm'],job_id=item['job_id'],revision=log['revision'],seed=item['seed'])
        write(OUT/(key+'.json'),result)
        made.extend(result['attempts'])
        print(key,[r['state'] for r in result['attempts']],flush=True)
    ready()
    costs={a['job_id']:a['duration_ms']for a in made if a['job_id']}
    write(OUT/'seal.json',dict(inputs=digest((LAB/'sealed.json').read_bytes()),version=frozen['sources'][registered],
          counts=dict(Counter(a['state']for a in made)),
          deliveries=dict(Counter(a['state']for a in made if a['normal'])),
          unique_jobs=len(costs),duration_ms=sum(costs.values()),
          files={p.relative_to(OUT).as_posix():digest(p.read_bytes())for p in sorted(OUT.rglob('*.json'))
                 if p!=OUT/'seal.json'}))


if __name__=='__main__':run()
