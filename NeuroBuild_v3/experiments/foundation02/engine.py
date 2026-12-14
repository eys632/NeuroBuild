"""FreeCAD Part command interpreter, plus loading and serialization of results."""
import json
import os
import sys
from pathlib import Path
from math import cos, sin, radians
from . import boxes, profiles, mesh

lib = os.environ.get("FREECAD_LIB", "/usr/lib/freecad/lib")
if Path(lib).is_dir():
    sys.path.insert(0,lib)
import FreeCAD as App
import Part
import MeshPart

V = App.Vector
O = V(0,0,0)
Z = V(0,0,1)


def dumps(data):
    return json.dumps(data,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()


def wire(sketch):
    if isinstance(sketch,dict):
        return Part.Wire([Part.makeCircle(sketch['radius'],V(*sketch['center']),V(*sketch['normal']))])
    start=cur=V(*sketch[0])
    edges=[]
    for elem in sketch[1:]:
        if len(elem)==2:
            end=V(*elem[1])
            edges.append(Part.Arc(cur,V(*elem[0]),end).toShape())
        else:
            end=V(*elem)
            edges.append(Part.makeLine(cur,end))
        cur=end
    if (cur-start).Length>1e-8:
        edges.append(Part.makeLine(cur,start))
    return Part.Wire(edges)


def feature(cmd):
    op,*args=cmd
    if op=='extrude':
        return Part.Face(wire(args[0])).extrude(V(*args[1]))
    if op=='revolve':
        return Part.Face(wire(args[0])).revolve(V(*args[1]),V(*args[2]),args[3])
    if op=='loft':
        return Part.makeLoft([wire(s) for s in args[0]],True,True)
    if op=='sweep':
        path=Part.Wire([Part.Arc(*[V(*p) for p in args[1]]).toShape()])
        return path.makePipeShell([wire(args[0])],True,True)
    raise ValueError(op)


def solid(method,commands):
    if not 0<len(commands)<=128:
        raise ValueError('feature budget')
    add,cut=[],[]
    for role,*cmd in commands:
        if method=='A':
            x,y,z,a,b,c,rot=cmd
            s=Part.makeBox(a,b,c,V(x,y,z))
            if isinstance(rot,list):
                tilt,rot=rot
                s.rotate(O,V(0,1,0),tilt)
            if rot:
                s.rotate(O,Z,rot)
        else:
            if method=='B' and cmd[0]!='extrude':
                raise ValueError('unsupported method B command')
            s=feature(cmd)
        {'add':add,'subtract':cut}[role].append(s)
    out=add[0] if len(add)==1 else add[0].fuse(add[1:])
    if cut:
        out=out.cut(cut)
    return out


def build(method,parts):
    """Generate instructions and output, excluding serialization, meshing and load."""
    objects,recipes=[],[]
    verts,faces=[],[]
    ops=0
    for part in parts:
        key,p=part['key'],part['p']
        angle,offset=part.get('zdeg',0),part.get('move',[0,0,0])
        if method=='D':
            v,f=mesh.build(key,p)
            n=len(verts)
            if angle or any(offset):
                a=radians(angle)
                c,s=cos(a),sin(a)
                v=[[x*c-y*s+offset[0],x*s+y*c+offset[1],z+offset[2]] for x,y,z in v]
            verts.extend(v)
            faces.extend([[i+n,j+n,k+n] for i,j,k in f] if n else f)
            continue
        cmd=boxes.program(key,p) if method=='A' else profiles.program(method,key,p)
        ops+=len(cmd)
        s=solid(method,cmd)
        if angle:
            s.rotate(O,Z,angle)
        if any(offset):
            s.translate(V(*offset))
        recipes.append([angle,offset,cmd])
        objects.append(s)
    if method=='D':
        return (verts,faces),[verts,faces],len(faces)
    return (objects[0] if len(objects)==1 else Part.makeCompound(objects)),recipes,ops


def reload_shape(method,shape,folder):
    if method=='D':
        path=folder/'output.json'
        path.write_bytes(dumps(shape))
        return json.loads(path.read_bytes()),path
    path=folder/'output.brep'
    path.write_bytes(shape.exportBrepToString().encode('ascii'))
    restored=Part.Shape()
    restored.importBrepFromString(path.read_bytes().decode('ascii'))
    if not restored.isValid() or len(restored.Solids)<1:
        raise ValueError("invalid reopened solid")
    return restored,path


def triangulate(method,shape,deflection=.18):
    if method=='D':
        return shape
    m=MeshPart.meshFromShape(Shape=shape,LinearDeflection=deflection,
                             AngularDeflection=.14,Relative=False)
    v,f=m.Topology
    return [[a.x,a.y,a.z] for a in v],f
