# Evaluator-only laboratory feasibility witnesses. Not imported by online tools.
import ifcopenshell
from bimkit import Scene, pose
model = ifcopenshell.open("/job/input.ifc")
s = Scene(model)
table=model.by_guid(TABLE)
bench=model.by_guid(BENCH)
panel=model.by_guid(PANEL)


def shift(product,delta):
    s.place(product,s.translated(s.world(product),*delta))


def center(product):
    lo,hi=s.bounds(product,world=True)
    return np.array([*(.5*(lo+hi))[:2],lo[2]])


def cube(size,p,label,kind="IfcBuildingElementProxy"):
    x,y,z=p
    return s.product(kind,label,s.box(*size),pose(x-.5*size[0],y-.5*size[1],z))


if key in ("a","b"):
    if key=="b":
        # The second model uses millimetres, and this placement starts at +30 degrees.
        s.place(table,s.rotated(s.world(table),15))
    layout=([(-2.8,-.5,0),(1.6,1.45,0),(3.8,2.135,0)] if key=="a" else
            [(-3.1,1.3,0),(3.3,-1.6,0),(-1.1,2.135,0)])
    for obj,goal in zip((table,bench,panel),layout):
        shift(obj, np.array(goal)-center(obj))
elif key in ("F1","F2"):
    obj=bench if key=="F1" else table
    shift(obj,[0,.42,0])
    obj.Name="East" if defect else "EastWing"
elif key in ("F3","F4"):
    # Reverse creation order to exercise order-free matching.
    s.product("IfcBuildingElementProxy","Round",s.extrude(s.disk(.18),.75),
              pose(0,(-2.4 if (key=="F4") != defect else .4),0))
    cube([.5,.6,.3],[0,-1,0],"Rectangular")
elif key in ("F5","F6"):
    d=-.55/np.sqrt(2)
    shift(table,[d,d,0] if (key=="F5") != defect else [-.55,0,0])
elif key in ("F7","F8"):
    shift(bench,[.3,0,0])
    x=.8 if (key=="F7") != defect else .1
    cube([.5,.4,.6],[x,1.45,0],"Furniture","IfcFurniture")
elif key in ("F9","F10"):
    z=.4 if (key=="F9") != defect else .5
    cube([.3,.2,.1],[3,-2,z],"Upper")
    cube([.8,.6,.4],[3,-2,0],"Lower")
elif key in ("F11","F12"):
    leg=.8 if (key=="F11") != defect else -.8
    p=[(0,0),(leg,0),(0,-.5)]
    if leg>0:
        p.reverse()
    s.product("IfcBuildingElementProxy","Triangular",s.extrude(s.polygon(p),.35),pose(3,2,0))
else:
    raise ValueError("unknown evaluator fixture")
model.write("/work/candidate.ifc")
