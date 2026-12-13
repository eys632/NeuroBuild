"""Guest only. Evaluate the same predicates for both sides, without variant name, label, or recipe."""
def check():
    from ifcopenshell.util.element import get_pset
    assert model.schema=='IFC4' and scale==1.
    assert not details['overlaps'] and not details['voids']
    assert all(v['box'] and v['closed'] for v in items.values())
    sha=sha256(raw).hexdigest()
    footprint=dict(roots=roots,scope=protected_graph(model,extra,options['edits']),
                   items={k:{f:v[f]for f in ('kind','storey','local','name','centre','matrix','world')}
                          for k,v in items.items()})
    if not prior_record:
        return dict(sha256=sha,original=footprint)
    assert set(prior_record['items'])<=set(items)
    assert all(roots.get(k)==v for k,v in prior_record['roots'].items())
    assert footprint['scope']==prior_record['scope']
    defects=[]
    role=rule.get('required_role')
    side=inspect_use(model,set(prior_record['roots']),set(options['edits']),role) if role else None
    if side and side['state']!='aligned':defects.append('purpose')
    property_links=[]
    group_links=[]
    for k in sorted(extra):
        o=model.by_guid(k)
        if o.is_a('IfcRelDefinesByProperties'):
            p=o.RelatingPropertyDefinition
            assert len(o.RelatedObjects)==1 and p.Name=='ResearchMarker'
            obj=o.RelatedObjects[0]
            assert get_pset(obj,p.Name,'Flag')=='enabled'
            property_links.append(dict(link=k,subject=obj.GlobalId,property=p.Name+'.Flag',actual='enabled'))
        elif o.is_a('IfcRelAssignsToGroup'):
            assert o.RelatingGroup.Name=='Collection'
            group_links.append(dict(link=k,members=sorted(i.GlobalId for i in o.RelatedObjects)))
        elif not o.is_a('IfcProduct'):
            assert o.is_a() in ('IfcPropertySet','IfcGroup','IfcRelContainedInSpatialStructure')
    if property_links:
        assert len(property_links)==1
        defects.append('properties')
    if group_links:
        assert len(group_links)==1 and group_links[0]['members']==sorted(options['edits'])
        defects.append('relations')
    changes={}
    expected_names=rule.get('rename',{})
    actual_names={}
    for k,old in prior_record['items'].items():
        new=items[k]
        assert all(new[f]==old[f]for f in ('storey','kind','local'))
        if new['name']!=old['name']:actual_names[k]=new['name']
        d=np.array(new['centre'])-old['centre']
        oldT,newT=map(np.asarray,(old['matrix'],new['matrix']))
        turned=not near(oldT[:3,:3],newT[:3,:3],1e-6)
        if turned:
            assert near(oldT[:3,:3]@np.diag([-1.,-1.,1.]),newT[:3,:3],1e-6)
            defects.append('rotation')
        else:
            assert near(newT[:3,3]-oldT[:3,3],d,1e-6)
        if k not in options['edits']:
            assert old['world']==new['world'] and not turned and old['name']==new['name']
            continue
        expected=rule.get('shift',{}).get(k,[0.,0.,0.])
        if not near(d,expected,1e-6):
            if k not in rule.get('shift',{}):defects.append('prohibited_movement')
            elif near(-d,expected,1e-6):defects.append('direction')
            else:raise ValueError('Unexpected magnitude')
        changes[k]=dict(delta=rounded(d),rotation_changed=turned,
                        expected=expected,name=[old['name'],new['name']],centre=new['centre'])
    if actual_names!=expected_names:
        if sorted(actual_names.values())==sorted(expected_names.values()):defects.append('target')
        elif expected_names and not actual_names:defects.append('missing_name')
        else:raise ValueError('Unexpected name delta')
    solids=[]
    for k in sorted(additions,key=lambda key:items[key]['centre'][0]):
        item=items[k]
        assert item['outside_m2']<1e-7 and item['storey']==items[options['anchor']]['storey'] and item['storey']
        contact=[]
        for uid in prior_record['items']:
            s=geo[uid]
            if abs(geo[k].low[2]-s.high[2])>1e-6:continue
            foot=flat(geo[k],[0,1])
            if foot.difference(flat(s,[0,1])).area<1e-7:contact.append(uid)
        assert len(contact)==1
        if rule.get('on'):
            if rule['on'] not in contact:defects.append('support_offset')
            assert near(geo[k].center[:2],geo[contact[0]].center[:2],1e-6)
        else:assert contact[0]==options['floor']
        solids.append(dict(id=k,shape_hash=item['world'],kind=item['kind'],centre=item['centre'],
                           support=contact[0],volume=item['volume'],size=item['size'],storey=item['storey']))
        if 'gap'in rule:
            g=item['gap']
            assert rule['anchor']==options['anchor'] and g['facing_m']>0 and g['blocked_m2']<1e-7 and g['signed_gap_m']>0
            assert abs(geo[k].center[1]-anchor.center[1])<1e-6
            distance=float(geo[k].center[0]-anchor.center[0])
            assert distance>0
            if abs(g['signed_gap_m']-rule['gap'])>1e-6:
                assert abs(distance-rule['gap'])<=1e-6
                defects.append('gap')
            solids[-1].update(gap=g,center_distance=distance)
    sizes=rule.get('sizes',[])
    assert len(solids)==len(sizes)
    if 'centers'in rule:
        assert near([a['centre'][:2]for a in solids],rule['centers'],1e-6)
    if not near([a['size']for a in solids],sizes,1e-6):
        assert len(sizes)==2 and near([a['size']for a in solids],sizes[::-1],1e-6)
        defects.append('assignment')
    return dict(sha256=sha,defects=defects,changes=changes,solids=solids,property_links=property_links,
                group_links=group_links,use=side,prior_graph=footprint['scope'],
                world_digest=fingerprint(sorted((k,x['triangles'])for k,x in items.items())))

print(json.dumps(check(),allow_nan=False,ensure_ascii=False,separators=(',',':')))
Path('/work/candidate.ifc').write_bytes(raw)
