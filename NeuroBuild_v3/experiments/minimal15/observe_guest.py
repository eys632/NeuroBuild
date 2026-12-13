"""Executed as part of the fixed guest-only independent probe."""
def frame_record(k):
    matrix=placement.get_local_placement(elements[k].ObjectPlacement)
    matrix[:3,3]*=unit.calculate_unit_scale(model)
    if not np.allclose(matrix[:3,:3].T@matrix[:3,:3],np.eye(3),atol=1e-8,rtol=0) or not np.isclose(np.linalg.det(matrix[:3,:3]),1):
        return None
    local=(meshes[k].points-matrix[:3,3])@matrix[:3,:3]
    verts=np.rint(local*1e6).astype(np.int64)
    return dict(T=matrix.round(9).tolist(),local=fingerprint(verts[np.lexsort(verts.T[::-1])].tolist()))


def support_record(k):
    if not items[k]['vertical_prism'] or not items[k]['closed']:return None
    contacts=[]
    for ref,m in meshes.items():
        if ref==k or ref in features or not items[ref]['vertical_prism'] or not items[ref]['closed']:continue
        if abs(float(meshes[k].low[2]-m.high[2]))>EPS:continue
        area=projection(k).intersection(projection(ref)).area
        if area>EPS:contacts.append(dict(id=ref,contact_m2=area))
    return contacts


def evidence15():
    supplement=augment()
    supplement['frames']={k:frame_record(k) for k in options['selected'] if k in meshes}
    if options['roots'] is not None:
        supplement['contacts']={k:support_record(k) for k in supplement['objects'] if k not in features}
    if options.get('map_only'):
        frames=supplement['frames']
        fixed=next((v['T'] for v in frames.values() if v),None)
        records={}
        for k,m in meshes.items():
            if k in features:continue
            points=m.points
            row=dict(world=rounded(np.stack((m.low,m.high))))
            if fixed:
                matrix=np.array(fixed)
                local=(points-matrix[:3,3])@matrix[:3,:3]
                row['relative']=rounded(np.stack((local.min(0),local.max(0))))
            p=projection(k)
            if p.geom_type=='Polygon' and len(p.exterior.coords)<=13:
                row['outline']=rounded(np.array(p.exterior.coords[:-1]))
            records[k]=row
        supplement['spatial_map']=dict(unit='m',axes='XYZ; outline XY; world and relative bounds are min,max',
            frame=next((k for k,v in frames.items() if v),None),relative_to_world=fixed,objects=records,
            scope='AABB per frame and simple projected exterior where available. No clearance or support inference.')
    return supplement
