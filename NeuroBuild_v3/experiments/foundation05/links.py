"""Post-hoc lineage for validated F2 prefixes. Never scores or edits a design.

Trace the declared numeric dependencies, not a required design strategy. A
zero delta at two values is not proof that an expression is identically flat.
Metrics without an object ID are compared at scene level. Reordered triangle
indices and reversed winding are ignored, but different triangulations can
still change the mesh digest without changing geometry.
"""
from collections import Counter
import math

import core
from core import lang


def _refs(value, role):
    if type(value) is list:
        for i, element in enumerate(value):
            yield from _refs(element, f'{role}[{i}]')
    elif type(value) is str:
        yield role, value[1:]


def _numeric(rows, inputs):
    """Evaluate the same bounded scalar operations only. Never invoke CAD."""
    values = dict(inputs)
    errors = {}
    for name, (op, *args) in rows:
        if lang.SPECS[op][0] != 'n':
            continue
        try:
            numbers = [values[v[1:]] if type(v) is str else v for v in args]
            if op in lang.MATH:
                x = lang.MATH[op](*numbers)
            else:
                x = {'sin': math.sin, 'cos': math.cos}[op](math.radians(numbers[0]))
            if not math.isfinite(x) or abs(x) > 1_000_000:
                raise ValueError('range')
            values[name] = x
        except (ArithmeticError, ValueError, KeyError) as exc:
            errors[name] = type(exc).__name__
    return values, errors


def _same(left, right):
    if left is None or right is None:
        return None
    return math.isclose(left, right, rel_tol=1e-12, abs_tol=1e-9)


def _mesh_digest(obs, obj):
    """Hash stored triangle triples; no geometry reconstruction on this path."""
    span = obj.get('triangle_range')
    mesh = obs.get('mesh', {})
    if not span or not (0 <= span[0] < span[1] <= len(mesh.get('f', []))):
        return None
    triangles = [sorted(mesh['v'][v] for v in f) for f in mesh['f'][span[0]:span[1]]]
    return core.digest(core.encode(sorted(triangles)))


def _sample(obs, name):
    obj = obs.get('objects', {}).get(name)
    if obj is None:
        return None
    return dict(sha256=obj.get('sha256'), bounds=obj.get('bounds'), volume=obj.get('volume'),
                valid=obj.get('valid'), mesh_sha256=_mesh_digest(obs, obj))


def _measurement(before, after, linked):
    pair = dict(before=before, after=after, linked=linked, measured_change=None,
                brep_changed=None, mesh_changed=None, status='unmeasured')
    if before is None or after is None:
        return pair
    for attr, key in (('sha256','brep_changed'), ('mesh_sha256','mesh_changed')):
        if before[attr] and after[attr]:
            pair[key] = before[attr] != after[attr]
    if not before.get('bounds') or not after.get('bounds') or None in (before['volume'],after['volume']):
        return pair
    db = [b-a for a,b in zip(before['bounds'],after['bounds'],strict=True)]
    dv = after['volume'] - before['volume']
    pair.update(delta_bounds=db, delta_volume=dv)
    if max(map(abs,db)) > 1e-7 or not math.isclose(
            before['volume'],after['volume'],abs_tol=1e-6,rel_tol=1e-10):
        pair.update(status='bounds_or_volume_changed', measured_change=True)
    elif pair['brep_changed'] is False:
        pair.update(status='same_brep', measured_change=False)
    elif pair['mesh_changed'] is False:
        pair.update(status='same_samples')
    else:
        pair.update(status='geometry_uncertain')
    return pair


def _metrics(first, later):
    """Retain target/actual differences, including fixed exceptions. No label-to-ID inference."""
    def index(obs):
        out, occurrence = {}, Counter()
        for m in obs.get('metrics', []):
            key = (m.get('object_id'), m['label'], m.get('unit',''))
            occurrence[key] += 1
            out[key+(occurrence[key],)] = m
        return out
    if not first or not later:
        return None
    a,b = index(first), index(later)
    records = []
    for key in dict.fromkeys([*a,*b]):
        aa, bb = a.get(key,{}), b.get(key,{})
        if (aa and bb and aa.get('ok') and bb.get('ok') and
                all(aa.get(k)==bb.get(k) for k in ('target','actual'))):
            continue
        records.append(dict(object_id=key[0], label=key[1], unit=key[2], occurrence=key[3],
                            actual=[aa.get('actual'),bb.get('actual')],
                            target=[aa.get('target'),bb.get('target')],
                            ok=[aa.get('ok'),bb.get('ok')]))
    return records


def analyze(task, commands, result, observed):
    """JSON-friendly diagnostic only. Compare start with its separate x/y edits.

    commands is the adopted prefix, not the rejected next step. Output and
    guard reachability are independent. All scores belong to the prior judge.
    """
    inputs, outputs = task['inputs'], task['outputs']
    rows = lang.parse('F2',core.string(commands)) if commands else []
    lang.bind(rows, inputs, [])  # partial programs need not have every solid
    deps = {x:{x} for x in inputs}
    kinds = {x:'n' for x in inputs}
    refs, nodes = {}, {}
    for name, (op,*args) in rows:
        kind, roles, _ = lang.SPECS[op]
        kinds[name] = kind
        refs[name] = dict(pair for role,val in zip(roles.split(),args,strict=True)
                          for pair in _refs(val,role))
        deps[name] = set().union(*(deps[parent] for parent in refs[name].values()))
        nodes[name] = dict(op=op, kind=kind, refs=refs[name], inputs=sorted(deps[name]))
    solids = [x for x in outputs if kinds.get(x)=='s']
    guard_nodes = [x for x in refs if kinds[x]=='b']
    reaches = {x:({x} if x in solids else set()) for x in kinds}
    guards = {x:({x} if x in guard_nodes else set()) for x in kinds}
    for name in reversed(refs):
        for parent in refs[name].values():
            reaches[parent].update(reaches[name])
            guards[parent].update(guards[name])
    for name,node in nodes.items():
        node.update(outputs=sorted(reaches[name]), guards=sorted(guards[name]))
    arithmetic = [n for n in refs if kinds[n]=='n']
    unused = [n for n in arithmetic if not (reaches[n] or guards[n])]
    info = dict(nodes=nodes, missing_outputs=[n for n in outputs if n not in solids],
                unused_math=unused, guard_only_math=[n for n in arithmetic if guards[n] and not reaches[n]],
                unused_geometry=[n for n in refs if kinds[n] in 'ws' and not reaches[n]], inputs={})
    steps = result.get('steps',{})
    initial = observed.get('start') or {}
    before, errors = _numeric(rows,inputs)
    info['initial_numeric_errors'] = errors
    samples = {k:_sample(initial,k) for k in initial.get('objects',{})}
    for k in inputs:
        # Use the actual stored parameter states, not guessed edit magnitudes.
        label = next((s for s in ('x','y') if s in steps and
                      {a for a,v in inputs.items() if steps[s].get('p',{}).get(a) != v} == {k}
                      and set(steps[s]['p'])==set(inputs)), None)
        step = steps.get(label,{})
        later = observed.get(label) or {}
        after, errors = _numeric(rows,step['p']) if label else ({},{})
        pair = dict(outputs=sorted(reaches[k]), guards=sorted(guards[k]),
                    guard_only=bool(guards[k] and not reaches[k]),
                    unused_math=[n for n in unused if k in deps[n]],
                    stage=label, status=step.get('status'), values=[inputs[k],after.get(k)],
                    numeric_errors=errors, slots=[], cancellations=[], flat_outputs=[],
                    measurements={}, metrics=_metrics(initial,later),
                    observed_pass=[initial.get('pass'),later.get('pass')])
        info['inputs'][k] = pair
        for name in arithmetic:
            if k not in deps[name]:
                continue
            if _same(before.get(name),after.get(name)) and any(
                    _same(before.get(r),after.get(r)) is False for r in refs[name].values()):
                pair['cancellations'].append(dict(name=name, values=[before[name],after[name]],
                                                  outputs=sorted(reaches[name]),guards=sorted(guards[name])))
        for name, fields in refs.items():
            if kinds[name] not in 'ws':
                continue
            for role, r in fields.items():
                if kinds[r]=='n' and k in deps[r]:
                    a,b = before.get(r),after.get(r)
                    pair['slots'].append(dict(node=name, role=role, ref=r, outputs=sorted(reaches[name]),
                                              values=[a,b], same=_same(a,b)))
        for output in sorted(reaches[k]):
            slots = [s for s in pair['slots'] if output in s['outputs']]
            if slots and all(s['same'] is True for s in slots):
                pair['flat_outputs'].append(output)
        names = dict.fromkeys([*outputs, *samples, *later.get('objects',{})])
        for name in names:
            pair['measurements'][name] = _measurement(
                samples.get(name), _sample(later,name), name in reaches[k])
    return info
