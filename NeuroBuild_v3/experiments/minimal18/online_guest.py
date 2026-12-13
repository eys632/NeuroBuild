"""Guest extension of the versioned evidence engine. No use of the designer's poses, reports or a reference design."""
base_compare=compare
base_rights=rights
base_reinforce=reinforce


def rights(scope,m,e):
    access=base_rights(scope,m,e)
    for rule in scope['restrictions']:
        k,f=rule['subject'],rule['field']
        keys=[k] if k in access['observed'] else access['observed'] if k in ('all','original') else []
        for uid in keys:
            diff=access['observed'][uid]
            if (f=='*' and diff) or f in diff:
                access['violations'].append('protected '+uid+' '+f)
    return access


def centroid(item,obj,point):
    if not item or 'min' not in item or not item.get('vertical_prism'):return
    xy=obj.get('xy_center_m')
    if not xy and accepts_face(item,obj):
        xy=[(p+q)/2 for p,q in zip(item['min'][:2],item['max'][:2])]
    if xy:
        z=item['min'][2] if point=='bottom_center' else (item['min'][2]+item['max'][2])/2
        return list(xy)+[z]


def accepts_face(item,obj):
    if obj.get('fills_bounds') or item.get('fills_bounds'):return True
    if not item.get('closed') or not item.get('vertical_prism'):return False
    extents=[h-l for l,h in zip(item['min'],item['max'])]
    # Exact volume equality for a closed prism proves it fills the bounding solid.
    return math.isclose(math.prod(extents),item['volume_m3'],rel_tol=1e-8,abs_tol=1e-10)


def check_row(r,k,ref,m,e,t,access):
    name=r['metric']
    rule=dict(r,reference=ref)
    primary=m['details']['original']
    now=m['details']['candidate']
    prior=primary if r.get('at')=='initial' else now
    a,b=now['items'].get(k),prior['items'].get(ref)
    ao=m['extra']['objects'].get(k,{})
    bo=prior['supplement'].get('objects',{}).get(ref,{})
    relation=name in ('aligned','relative_delta')
    if relation or name=='center':
        val=None
        pa=centroid(a,ao,r.get('point'))
        pb=centroid(b,bo,r.get('point')) if relation else [0]*3
        basis=t['frames'].get(ref)
        if pa and pb and r['axis'] in ('X','Y','Z','XY','XYZ'):
            v=[x-y for x,y in zip(pa,pb)]
            if r['frame']=='initial_local':
                trusted=primary['supplement']['frames'].get(ref,{}).get('T')
                if not trusted or not basis or any(abs(trusted[i][j]-basis[i][j])>1e-6 for i in range(3) for j in range(4)):
                    v=None
                else:
                    v=typed.axes(v,basis)
            elif r['frame']!='world':v=None
            if v:val=[v['XYZ'.index(x)] for x in r['axis']]
        obs=dict(subject=r['subject'],observed_id=k,metric=name,unit='m',frame=r['frame'],axis=r['axis'],
            reference=ref,origin='independent',method='projected centroid and solid Z planes',
            value=val,points=[pa,pb],valid=val is not None,original=e['base'],candidate=e['id'],jobs=m['job_ids'][:2])
        ok=eq(obs,rule)
        state='unknown' if ok is None else 'supported' if ok else 'conflict'
    elif name in ('gap','clear_facing','relative_side') and (
            not a or not b or ref==k or r['frame']!='world' or r.get('at')=='initial'
            or not accepts_face(a,ao) or not accepts_face(b,bo)):
        state='unknown'
        obs=dict(subject=r['subject'],observed_id=k,metric=name,unit=r['unit'],frame=r['frame'],axis=r['axis'],
            reference=ref,origin='independent',method='no certified facing planes',valid=False,
            value=None,original=e['base'],candidate=e['id'],jobs=m['job_ids'][:2])
    else:
        row=base_compare(rule,k,m,e,t,access)
        obs,state=row['observed'],row['state']
    obs.pop('measurement_id',None)
    v=obs.get('value')
    target=r['expected']
    if (isinstance(v,list) and isinstance(target,list) and len(v)==len(target)
        and all(type(x) in (float,int) for x in v+target)):
        delta=[x-y for x,y in zip(v,target)]
        obs.update(error=delta,correction=[-x for x in delta],target=target)
    obs.update(protected_id=r.get('protected_id'),point=r.get('point'),at=r.get('at'))
    obs['measurement_id']=fingerprint(obs)
    return dict(requirement=r,observed=obs,state=state)


def correspond(t,m,e,access):
    slots=[x['id'] for x in t['temporary']]
    ids=sorted(m['extra']['assembly']['ids'])
    cache={}
    def evaluate(mapping):
        rows=[]
        for i,r in enumerate(t['requirements']):
            obj=r['subject']
            ref=r.get('reference')
            key=mapping.get(obj,obj)
            anchor=mapping.get(ref,ref)
            if str(key).startswith('fresh') or str(anchor).startswith('fresh'):continue
            for item in (ids if obj=='each' else [key]):
                stamp=i,item,anchor
                if stamp not in cache:cache[stamp]=check_row(r,item,anchor,m,e,t,access)
                rows.append(cache[stamp])
        return rows
    if len(slots)!=len(ids) or len(set(ids))!=len(ids) or len(set(slots))!=len(slots) or len(ids)>6:
        return evaluate({}),['missing or excess physical objects for assignment']
    best=None
    for order in itertools.permutations(ids):
        binding=dict(zip(slots,order))
        rows=evaluate(binding)
        cost=sum(x['state']!='supported' for x in rows)
        if best is None or cost<best[0]:
            best=cost,rows,binding
        if cost==0:break
    access['binding']=best[2]
    return best[1],(['no joint witness'] if best[0] else [])


def check_roles(t,access):
    import ifcopenshell
    f=ifcopenshell.open('/job/input.ifc')
    out=[]
    for use in t['uses']:
        if use['kind']=='unspecified':continue
        uid=access.get('binding',{}).get(use['subject'],use['subject'])
        try:obj=f.by_guid(uid)
        except (RuntimeError,TypeError):obj=None
        desired=use['value']
        state='unknown'
        roles=[]
        if obj and use.get('field')=='void':
            features=[rel.RelatedOpeningElement for rel in getattr(obj,'HasOpenings',())]
            obj=features[0] if len(features)==1 else None
        if obj:
            roles=[getattr(obj,k,None) for k in ('PredefinedType','ObjectType')]
            if use['kind']=='ifc_class':
                state='supported' if obj.is_a(desired) else 'conflict'
            else:
                # Require structured role evidence. A free Name cannot confer an intended use.
                compatible=obj.is_a('IfcFurnishingElement') or obj.is_a('IfcBuildingElementProxy')
                if (use.get('field')=='void' and obj.is_a('IfcOpeningElement')
                    and re.search('개구|출입구|opening|aperture',desired,re.I)):
                    state='supported'
                elif compatible and any(desired.casefold()==str(v).casefold() for v in roles if v):
                    state='supported'
                elif obj.is_a('IfcColumn') and not re.search('기둥|column',desired,re.I):
                    state='conflict'
        out.append(dict(state=state,object=uid,observed=obj.is_a() if obj else None,
                        typed=roles,source=use))
    return out


def reinforce(t,m,e,d):
    d=base_reinforce(t,m,e,d)
    # Re-read actual IFC declarations in a process separate from the designer.
    d['roles']=check_roles(t,d['rights'])
    for role in d['roles']:
        if role['state']=='supported':continue
        msg='IFC role '+str(role['object'])+' '+role['state']+' '+str(role['observed'])
        d['violations' if role['state']=='conflict' else 'warnings'].append(msg)
        d['reasons'].append(msg)
        d['object_proof']['reasons'].append(msg)
        d['passed']=d['object_proof']['valid']=False
    return d
