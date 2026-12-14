"""Guest only. Independent measurements on re-opened serialized IFC4, in metres."""
from pathlib import Path
import json
import numpy as np
import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.shape
import ifcopenshell.util.unit
from shapely.geometry import LineString, box
from shapely.ops import unary_union, polygonize


def one(f, name):
    entity, = f.by_type(name)
    return entity


def shape(item):
    settings=ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    body=ifcopenshell.geom.create_shape(settings,item)
    xyz=np.array(body.geometry.verts).reshape((-1,3))
    indices=np.array(body.geometry.faces,dtype=int).reshape((-1,3))
    return xyz, indices, ifcopenshell.util.shape.get_volume(body.geometry)


def slice_pieces(p, faces, plane):
    segments=[]
    for tri in p[faces]:
        pts=[]
        for a,b in zip(tri,np.roll(tri,-1,axis=0)):
            if min(a[2],b[2]) < plane < max(a[2],b[2]):
                pts.append(np.round((a+(plane-a[2])/(b[2]-a[2])*(b-a))[:2],9))
        if len(pts)==2:
            segments.append(LineString(pts))
    return list(polygonize(unary_union(segments)))


def wall_section(v, faces):
    # Do not use the placement of the window or opening to locate the hole.
    # The tested cases are axis-parallel boxes rotated by 0 or 90 degrees.
    i=int(np.argmax(np.ptp(v,axis=0)[:2]))
    p=v[:,[i,1-i,2]].copy()
    if i: p[:,1]*=-1
    pieces=slice_pieces(p,faces,1.4)
    assert len(pieces)==2
    section=unary_union(pieces)
    span=float(p[:,0].max())
    gap=box(0,0,span,.2).difference(section)
    assert gap.geom_type=="Polygon"
    lo,y0,hi,y1=gap.bounds
    # Entire section, including both exposed faces.
    assert abs(gap.area-(hi-lo)*.2) < 1e-8 and abs(y0)<1e-7 and abs(y1-.2)<1e-7
    vertical=slice_pieces(p[:,[1,2,0]],faces,(lo+hi)/2)
    assert len(vertical)==2
    vg=box(0,0,.2,3).difference(unary_union(vertical))
    assert vg.geom_type=="Polygon" and abs(vg.area-.2)<1e-8
    assert np.allclose(vg.bounds,[0,.9,.2,1.9],atol=.0001,rtol=0)
    z=sorted(set(float(x) for x in p[:,2].round(8)))
    return dict(axis="XY"[i],center=(lo+hi)/2,width=hi-lo,wall_length=span,
                gap_bounds=gap.bounds,vertical_gap=vg.bounds, area=gap.area, through=True,z_breaks=z,
                bands=[poly.bounds for poly in pieces])


def inspect(raw):
    f=ifcopenshell.file.from_string(raw.decode("utf8"))
    assert f.schema=="IFC4"
    w,o,win=[one(f,k) for k in ["IfcWall","IfcOpeningElement","IfcWindow"]]
    void=one(f,"IfcRelVoidsElement")
    fill=one(f,"IfcRelFillsElement")
    assert void.RelatingBuildingElement==w and void.RelatedOpeningElement==o
    assert fill.RelatingOpeningElement==o and fill.RelatedBuildingElement==win
    v,faces,volume=shape(w)
    obs=wall_section(v,faces)
    u=ifcopenshell.util.unit.calculate_unit_scale(f)
    vf,_,_=shape(win)
    i="XY".index(obs["axis"])
    win_center=(vf[:,i].max()+vf[:,i].min())/2
    window_mesh=[float(np.ptp(vf[:,i])),float(np.ptp(vf[:,2])),float(vf[:,2].min())]
    assert np.allclose(window_mesh,[1.,1.,.9],atol=.0001,rtol=0)
    removed=np.prod(np.ptp(v,axis=0))-volume
    assert abs(removed-.2)<1e-6
    assert np.allclose([obs["wall_length"],obs["center"],obs["width"],win_center,
                        win.OverallWidth*u,win.OverallHeight*u], [6,3,1,3,1,1],atol=.0001,rtol=0)
    assert np.allclose(obs["z_breaks"], [0,.9,1.9,3], atol=.0001,rtol=0)
    return dict(window_mesh_width_height_sill_m=window_mesh,window_attr_m=[win.OverallWidth*u,win.OverallHeight*u],
                ifc=f.schema,engine=ifcopenshell.version,opening=obs,
                volume_m3=volume,removed_m3=float(removed),win_center=float(win_center),
                ids={x.is_a():x.GlobalId for x in (w,o,win,void,fill)},
                links=["wall-voids-opening","opening-fills-window"],
                constraint_links=len(f.by_type("IfcRelAssociatesConstraint")),
                properties={x.is_a():ifcopenshell.util.element.get_psets(x) for x in (w,o,win)})


def sign(raw):
    f=ifcopenshell.file.from_string(raw.decode("utf8"))
    centers={}
    for obj in f.by_type("IfcElement"):
        xyz,_,_=shape(obj)
        centers[obj.Name]=float((xyz[:,0].min()+xyz[:,0].max())/2)
    assert set(centers)=={"Left","Right","Sign"}
    return dict(centers=centers, constraint_links=len(f.by_type("IfcRelAssociatesConstraint")))


if __name__=="__main__":
    import ifcopenshell.util.element
    source=Path("/job/input.ifc").read_bytes()
    result=inspect(source) if PROBE=="wall" else sign(source)
    Path("/work/candidate.ifc").write_bytes(source)
    print(json.dumps(result,allow_nan=False))
