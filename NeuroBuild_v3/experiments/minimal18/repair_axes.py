"""Guest-only post-score script template. No consumption of model or solver targets."""
import hashlib
from math import hypot


def diff(a,b):
    return [round(x-y,8) for x,y in zip(a,b,strict=True)]


def diagnostics():
    ids=[]
    axes=[]
    err=None
    items=m['items']
    if kind=='control':
        if case==4 and selected[0] in items:
            uid=selected[0]
            err=diff(diff(items[uid]['min'],original['items'][uid]['min']),[0,-.65,0])
            ids=[uid]
            axes=['world_delta_'+k for k in 'XYZ']
        elif '1_geometry' in values and '2_geometry' in values:
            err=[]
            for tag in ('1_geometry','2_geometry'):
                row=values[tag]
                ids.append(row['id'])
                err+=diff(row['bottom_center'],row['goal']['xy']+[row['goal']['z']])
                axes += [tag[0]+'_bottom_'+k for k in 'XYZ']
        elif 'face_gap' in values:
            err=diff([values['face_gap'],values['y_difference']],[.8,0])
            ids=[selected[1]]
            axes=['signed_facing_gap','center_Y']
        elif 'target_world_delta' in values:
            change=diff(values['placement_delta'],values['target_world_delta'])
            ids=[selected[1]]
            frame=original['items'][ids[0]]['matrix']
            err=[round(sum(frame[i][j]*change[i] for i in range(3)),8) for j in range(3)]
            axes=['initial_local_'+k for k in 'XYZ']
    elif kind=='synthetic':
        ids=values['target_ids']
        axes=values['axis_labels']
        err=values['error_m']
    norm=None if err is None else round(hypot(*err),8)
    trend='unknown' if prior_norm is None or norm is None else (
        'down' if norm<prior_norm-1e-6 else 'up' if norm>prior_norm+1e-6 else 'same')
    hashes=sorted(r['triangle_hash'] for r in items.values() if r.get('triangle_hash'))
    mesh=hashlib.sha256(json.dumps(hashes,separators=(',',':')).encode()).hexdigest() if hashes else None
    tracked={uid:{k:items[uid].get(k) for k in ('name','min','max','matrix','contact_m2','storey')}
             for uid in ids if uid in items}
    return dict(ids=ids,axis_labels=axes,error_m=err,norm_m=norm,zero=None if norm is None else norm<=1e-6,
                flat=tracked,trend=trend,mesh=mesh)


assert hashlib.sha256(raw).hexdigest()==m['sha256']
assert original['sha256']==base_sha256
print(json.dumps(diagnostics(),allow_nan=False,separators=(',',':')))
Path('/work/candidate.ifc').write_bytes(raw)
