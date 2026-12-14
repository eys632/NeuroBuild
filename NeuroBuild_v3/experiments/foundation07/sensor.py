"""Read-only probe. Only common shape bindings, BREP and public dimensional inputs.
Appended after the neutral Record definition, before any scoring code.
"""
spec=json.loads(Path('expected.json').read_bytes())
p=spec['p']
r=Record()
cuts={}
def sense(op,key,*args):
    shape=r.shapes[key]
    b=limits(shape)
    if op=='bound':
        return b[args[0]]
    if op=='gap':
        other,k=args
        return b[k]-limits(r.shapes[other])[k+3]
    if op=='center':
        return list(shape.Solids[0].CenterOfMass)[args[0]]
    if op=='project':
        x,y,a,k=args
        c=shape.Solids[0].CenterOfMass
        t=radians(p[a]+90*k)
        return (c.x-x)*cos(t)+(c.y-y)*sin(t)
    if op in ('shift','span','face_min'):
        k=args[0]
        def edge(z):
            return [list(v.Point)[k] for v in shape.Vertexes if abs(v.Point.z-z)<.01]
        top=edge(b[5])
        if top and edge(b[2]):
            if op=='shift':
                return min(top)-min(edge(b[2]))
            return max(top)-min(top) if op=='span' else min(top)
    if op=='section':
        # Gaps inferred only if all specified material sections agree.
        points,n,i,quantity=args
        samples=[ranges(shape,V(*pt),X) for pt in points]
        cuts[str(points)]=samples
        if all(len(s)==n+1 for s in samples):
            edges=[(s[i][1],s[i+1][0]) for s in samples]
            a,b=edges[0]
            if all(max(abs(x-a),abs(y-b))<.05 for x,y in edges):
                return (a+b)/2 if quantity=='center' else (b-a)/2
    return None
values={k:sense(*v) for k,v in spec['case'].items()}
# Do not attach targets, scoring metrics, or case names.
data=dict(pid=os.getpid(),objects=r.data['objects'],values=values,cuts=cuts,metrics=[])
data['pass']=all(x['valid'] for x in data['objects'].values())
Path('observation.json').write_text(json.dumps(data,allow_nan=False),encoding='utf8')
