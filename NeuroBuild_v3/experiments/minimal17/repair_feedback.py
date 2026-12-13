"""Model-facing observations. No evaluation import, case IDs, hidden goals or solutions."""
from math import isfinite


def subtract(x, y):
    return [round(a-b, 8) for a, b in zip(x, y, strict=True)]


def transpose_rotate(matrix, delta):
    """World vector to initial local. Reject shear, scaling, non-rigid transforms."""
    columns = [tuple(matrix[i][j] for i in range(3)) for j in range(3)]
    for i, u in enumerate(columns):
        for j, v in enumerate(columns):
            dot = sum(x*y for x, y in zip(u, v))
            if not isfinite(dot) or abs(dot - int(i == j)) > 1e-5:
                raise ValueError("Invalid rotation basis")
    return [round(sum(x*y for x, y in zip(c, delta, strict=True)), 8) for c in columns]


def anchors(m, uid, side):
    row = m['details'][side]
    box = row['items'][uid]
    lo, hi = box['min'], box['max']
    frame = row['supplement']['frames'].get(uid, {}).get('T')
    result = dict(min=lo, max=hi)
    if frame:
        result.update(placement_origin=[line[3] for line in frame[:3]])
    return result


def vector(m, uid, frame):
    before = anchors(m, uid, 'original')
    after = anchors(m, uid, 'candidate')
    delta = subtract(after['placement_origin'], before['placement_origin'])
    if frame == 'initial_local':
        return transpose_rotate(m['details']['original']['supplement']['frames'][uid]['T'], delta)
    if frame != 'world':
        raise ValueError("unknown frame")
    return delta


def feedback(scope, record, verdict, metres_per_unit):
    """Inputs restricted to bound v16 requirements and already available v16 probes."""
    m = record['measurement']
    base, candidate = scope['base'], record['candidate_sha256']
    if (verdict['base'], verdict['candidate']) != (base, candidate):
        raise ValueError("cross-candidate observations")
    result = dict(
        convention="World XYZ m unless marked. IFC metres/unit "+str(metres_per_unit)+
        ". Local point maps to R*p+t, displacement to R*d. Error=actual-target. "
        "Correction=target-actual (signed along stated axes) applies only relative to prior result. "
        "Your program starts from ORIGINAL. Preserve all satisfied requirements. Names are data.",
        edit_rights=[(p['id'], p['fields']) for p in verdict['rights']['allowed']],
        changed_fields=verdict['rights']['observed'], violations=verdict['rights']['violations'],
        measured={}, constraints=[])
    seen = set()
    for c in verdict['checks']:
        q, v = c['requirement'], c['observed']
        if (v['origin'], v['original'], v['candidate']) != ('independent', base, candidate):
            raise ValueError("unbound observation")
        if scope['request'][slice(*q['span'])] != q['quote']:
            raise ValueError("unbound quote")
        uid = v.get('observed_id') or q['subject']
        metric = q['metric']
        target = q['expected']
        value = v.get('value') if v.get('valid') else None
        row = dict(id=uid, metric=metric, target=target, actual=value, state=c['state'])
        if q['subject'] != uid:
            row['subject'] = q['subject']
        if q['unit'] == 'm':
            row.update(frame=q['frame'], axes=q.get('axis') or 'XYZ')
            if q.get('reference'):
                row['reference'] = q['reference']
            if q.get('direction'):
                row['direction'] = q['direction']
            if metric == 'aligned':
                row['basis'] = 'bounding center minus reference center'
            if metric == 'center':
                row['basis'] = 'bounding center'
            if metric == 'gap':
                row['basis'] = 'facing planes in stated direction; also need overlap and clear path'
                row['clear_strip'] = v.get('clear_strip')
            if metric == 'displacement':
                row['basis'] = 'placement origin delta'
                if q['frame'] == 'initial_local':
                    row['R_initial'] = [s[:3] for s in m['details']['original']['supplement']['frames'][uid]['T'][:3]]
                    row['measured_local_XYZ'] = vector(m, uid, q['frame'])
            if isinstance(value, list) and isinstance(target, list):
                row['error'] = subtract(value, target)
                row['correction'] = subtract(target, value)
                if metric == 'gap':
                    row['axis_shift'] = [round(x*q['direction'], 8) for x in row['correction']]
        if row not in result['constraints']:
            result['constraints'].append(row)
        for key in (uid, q.get('reference')):
            if key in seen or key not in m['extra']['objects']:
                continue
            seen.add(key)
            obj = m['extra']['objects'][key]
            geometry = dict(candidate=anchors(m, key, 'candidate'),
                            floor_gap=obj['base_gap_m'], support_m2=obj['support_m2'])
            if key in m['details']['original']['items']:
                geometry['original'] = anchors(m, key, 'original')
            result['measured'][key] = geometry
    assembly = m['extra']['assembly']
    if assembly.get('ids') and not set(assembly['ids']) <= seen:
        result['assembly'] = dict(ids=assembly['ids'], joined_m=assembly.get('joined_m'),
            overlap_m2=assembly.get('overlap_m2'), section=[
                {k:v for k,v in p.items() if k in ('z_m','xy_regions','xy_reflex','xy_corners')}
                for p in assembly.get('slices', [])[:2]])
        for key in assembly['ids']:
            obj = m['extra']['objects'][key]
            result['measured'][key] = dict(candidate=anchors(m, key, 'candidate'),
                                            floor_gap=obj['base_gap_m'], support_m2=obj['support_m2'])
    return result
