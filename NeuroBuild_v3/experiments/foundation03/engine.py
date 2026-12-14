"""Shared interpreter. It receives only document.json, edit.json and static shapes for A."""
import json
import math
import operator
import re
import os
from pathlib import Path

import FreeCAD as App
import Part

V = App.Vector
NAME = re.compile('[A-Za-z][A-Za-z0-9_]{0,39}')
BINARY = {'+': operator.add, '-': operator.sub, '*': operator.mul, '/': operator.truediv}
UNARY = {'sin': lambda a: math.sin(math.radians(a)), 'cos': lambda a: math.cos(math.radians(a))}
COMPARE = {'>': operator.gt, '>=': operator.ge, '<': operator.lt, '<=': operator.le}


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def valid_id(key):
    need(isinstance(key, str) and NAME.fullmatch(key), 'identifier')
    return key


def number(v):
    need(type(v) in (int, float) and math.isfinite(v) and abs(v) <= 1e9, 'number')
    return v


def unique(items):
    result = {}
    for k, v in items:
        need(k not in result, 'duplicate identifier')
        result[k] = v
    return result


def load(name):
    return json.loads(Path(name).read_bytes(), object_pairs_hook=unique)


def write(name, value):
    with Path(name).open('x', encoding='utf8') as handle:
        json.dump(value, handle, allow_nan=False, ensure_ascii=False, separators=(',', ':'))


def refs(value):
    if isinstance(value, str):
        need(value.startswith('@'), 'reference')
        yield valid_id(value[1:])
    elif isinstance(value, list):
        for item in value:
            yield from refs(item)
    else:
        number(value)


def arrange(doc, inputs):
    kind = doc['kind']
    if kind == 'D':
        nodes = doc['graph']
    else:
        nodes = unique(doc['commands'])
    need(0 < len(nodes) <= 140 and not set(nodes).intersection(inputs), 'node set')
    deps = {}
    for key, cmd in nodes.items():
        valid_id(key)
        name, *args = cmd
        need(kind != 'B' or name not in BINARY | UNARY, 'numeric program')
        deps[key] = list(dict.fromkeys(refs(args)))
    ready = set(inputs)
    order = []
    pending = dict(nodes)
    while pending:
        key = next(iter(pending))
        if kind == 'D':
            key = next((k for k in pending if ready.issuperset(deps[k])), None)
            if key is None:
                missing = sorted({r for k in pending for r in deps[k]} - ready - set(pending))
                raise ValueError('missing ' + str(missing) if missing else 'cycle')
        need(ready.issuperset(deps[key]), 'missing or forward reference ' + key)
        order.append((key, pending.pop(key)))
        ready.add(key)
    return order, deps


def literal(row, path, new=None):
    need(0 < len(path) <= 6 and path[0] > 0, 'slot')
    for i in path:
        need(type(i) is int and 0 <= i < len(row), 'slot path')
        container, row = row, row[i]
    number(row)
    if new is not None:
        container[i] = number(new)
    return row


def edit(doc, request):
    kind = doc['kind']
    need(kind in ('A', 'B', 'C', 'D') and doc['units'] == ['mm','deg'], 'format')
    values = doc['inputs']
    for key, v in values.items():
        valid_id(key)
        number(v)
    need(type(request) is dict and len(request) <= 1, 'one edit only')
    if request:
        k, v = next(iter(request.items()))
        need(k in values, 'not editable')
        number(v)
    if kind == 'B':
        rows = unique(doc['commands'])
        need(doc['slots'].keys() == values.keys(), 'slots')
        for key, (node, *path) in doc['slots'].items():
            need(node in rows, 'slot target')
            old = literal(rows[node], path, request.get(key))
            need(old == values[key], 'slot disagrees')
    values.update(request)


def apply(op, a):
    if op in BINARY | UNARY:
        return number((BINARY | UNARY)[op](*(number(t) for t in a)))
    if op == 'rect':
        (x,y,z), w, h = a
        need(w > 0 and h > 0, 'size')
        a = [[[x,y,z],[x+w,y,z],[x+w,y+h,z],[x,y+h,z]]]
        op = 'polygon'
    if op == 'polygon':
        pts, = a
        return Part.makePolygon([V(*v) for v in pts+[pts[0]]])
    if op == 'circle':
        center, normal, radius = a
        need(radius > 0, 'radius')
        return Part.Wire([Part.makeCircle(radius,V(*center),V(*normal))])
    if op == 'arc':
        start, mid, end = a
        return Part.Wire([Part.Arc(V(*start),V(*mid),V(*end)).toShape()])
    if op == 'line':
        start,end = a
        return Part.Wire([Part.makeLine(V(*start),V(*end))])
    if op == 'extrude':
        w,d = a
        return Part.Face(w).extrude(V(*d))
    if op == 'revolve':
        w,center,axis,deg = a
        return Part.Face(w).revolve(V(*center),V(*axis),deg)
    if op == 'sweep':
        w,path = a
        return path.makePipeShell([w],True,True)
    if op == 'loft':
        sections, = a
        return Part.makeLoft(sections,True,True,False)
    if op in ('cut','union','intersect'):
        left,right = a
        return {'cut': left.cut, 'union': left.fuse, 'intersect': left.common}[op](right)
    if op == 'translate':
        shape,d = a
        out = shape.copy()
        out.translate(V(*d))
        return out
    if op == 'rotate':
        shape,center,axis,angle = a
        out = shape.copy()
        out.rotate(V(*center),V(*axis),angle)
        return out
    raise ValueError('unknown operation')


def run(doc, request, log):
    edit(doc,request)
    kind = doc['kind']
    outputs = doc['outputs']
    need(0 < len(outputs) <= 20, 'outputs')
    for k in outputs:
        valid_id(k)
    if kind == 'A':
        return {k:Part.read('static_'+k+'.brep') for k in outputs}
    values = {} if kind == 'B' else dict(doc['inputs'])
    order, log['dependencies'] = arrange(doc,values)

    def resolve(x):
        if isinstance(x,list):
            return [resolve(v) for v in x]
        if isinstance(x,str):
            need(x.startswith('@') and x[1:] in values, 'missing reference '+x)
            return values[x[1:]]
        return number(x)

    for name, (op,*args) in order:
        log['at'] = name
        values[name] = apply(op,resolve(args))
        log['order'].append(name)
        if type(values[name]) in (int,float):
            log['calculated'][name] = values[name]
    for label,op,left,right in doc.get('limits',[]):
        need(COMPARE[op](number(resolve(left)),number(resolve(right))), 'constraint '+valid_id(label))
    return {k:resolve(v) for k,v in outputs.items()}


def main():
    log = dict(pid=os.getpid(), version=[App.Version()[:3],Part.OCC_VERSION],
               order=[], calculated={}, ok=False)
    try:
        doc = load('document.json')
        shapes = run(doc,load('edit.json'),log)
        for key, shape in shapes.items():
            need(not shape.isNull() and shape.isValid() and len(shape.Solids)==1 and
                 shape.Solids[0].isClosed() and shape.Volume>0, 'invalid solid '+key)
        for key, shape in shapes.items():
            shape.exportBrep(key+'.brep')
        write('next.json', doc)
        log['ok'] = True
    except Exception as exc:
        log.update(error=type(exc).__name__+' '+str(exc)[:240])
    write('engine-log.json', log)


if __name__ == '__main__':
    main()
