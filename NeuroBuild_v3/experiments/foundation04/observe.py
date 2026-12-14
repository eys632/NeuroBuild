"""Read only the submitted BREP and the independent scorer's case and input state.

Adapted from foundation03's corrected observer. A split edge or an extra seam in
a coplanar face must not change the score. No access to the submitted program.
"""
from hashlib import sha256
from itertools import product
import json
from math import atan2, cos, degrees, dist, pi, radians, sin
import os
from pathlib import Path

import FreeCAD as App
import MeshPart
import Part


V = App.Vector
X, Y, Z = V(1, 0, 0), V(0, 1, 0), V(0, 0, 1)
LENGTH, ANGLE, FRACTION, MATERIAL = 0.05, 0.01, 1.e-4, 0.01
EPS = 1.e-6


def ranges(shape, origin, unit):
    """Actual material intervals along a unit vector, in mm from origin."""
    chord = shape.common(Part.makeLine(origin - unit * 20000, origin + unit * 20000))
    spans = []
    for edge in chord.Edges:
        coordinates = [(pt.Point - origin).dot(unit) for pt in edge.Vertexes]
        if max(coordinates) - min(coordinates) > EPS:
            spans.append([min(coordinates), max(coordinates)])
    merged = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1] + EPS:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def widths(points):
    return [max(axis) - min(axis) for axis in zip(*points)]


def limits(shape):
    bb = shape.optimalBoundingBox(False, False)
    return [bb.XMin, bb.YMin, bb.ZMin, bb.XMax, bb.YMax, bb.ZMax]


def mismatch(a, b):
    if len(a) != len(b):
        return None
    return max((abs(x-y) for x, y in zip(a, b)), default=0.)


def surface_samples(face):
    # Centre of mass lies on the plane even for planar faces with holes.
    points = [list(v.Point) for v in face.Vertexes]
    points.append(list(face.CenterOfMass))
    for e in face.Edges:
        if e.Length>EPS:
            points.append(list(e.valueAt((e.FirstParameter+e.LastParameter)*.5)))
    return points


def boundary_error(shape, expected, planes):
    """A required corner still needs to be present. Extra seams may lie on a face."""
    actual = [list(pt.Point) for pt in shape.Vertexes]
    if not actual:
        return None
    worst = max(min(dist(p, q) for p in actual) for q in expected)
    for face in shape.Faces:
        # Inward is positive. All samples must touch a single common plane,
        # and no sample may escape through one of the other supporting planes.
        rows = [planes(*pt) for pt in surface_samples(face)]
        worst = max(worst, -min(map(min,rows)), min(max(map(abs,c)) for c in zip(*rows)))
    return worst


def rect_planes(x0, y0, z0, w, d, h):
    return lambda x,y,z: (x-x0, y-y0, z-z0, x0+w-x, y0+d-y, z0+h-z)


class Record:
    def __init__(self):
        self.data = dict(pid=os.getpid(), version=[App.Version()[:3], Part.OCC_VERSION],
                         objects={}, metrics=[], mesh=dict(v=[], f=[]))
        self.shapes = {}
        for path in sorted(Path.cwd().glob("*.brep")):
            before = sha256(path.read_bytes()).hexdigest()
            shape = Part.read(str(path))
            key = path.stem
            if shape.isNull() or not shape.Solids:
                self.data["objects"][key] = dict(sha256=before,valid=False,solids=0)
                self.add(key+" 실체", 0, 1, "개")
                continue
            self.shapes[key] = shape
            solid = shape.Solids[0]
            valid = (shape.isValid() and len(shape.Solids) == 1 and solid.isClosed()
                     and shape.Volume > 0 and all(len(getattr(shape,k))==len(getattr(solid,k))
                     for k in ("Shells","Faces","Wires","Edges","Vertexes")))
            self.data["objects"][key] = dict(sha256=before, valid=valid, bounds=limits(shape),
                                            volume=shape.Volume, solids=len(shape.Solids))

    def add(self, label, actual, target, unit="", tol=0):
        ok = actual is not None and (abs(actual-target) <= tol
                                    if isinstance(target, (float, int)) else actual == target)
        self.data["metrics"].append(dict(label=label, actual=actual if actual is not None else "측정 불가",
                                         target=target, ok=ok, unit=unit, tolerance=tol))

    def mm(self, label, actual, target=0.):
        self.add(label, actual, target, "mm", LENGTH)

    def volume(self, key, label, expected):
        self.add(label, self.shapes[key].Volume, expected, "mm³", FRACTION*expected)

    def cuboid(self, key, label, base, dimensions):
        shape = self.shapes[key]
        x, y, z = base
        w, d, h = dimensions
        corners = list(product([x, x+w], [y, y+d], [z, z+h]))
        self.mm(label+" 경계 오차", boundary_error(shape, corners, rect_planes(x,y,z,w,d,h)))
        self.volume(key, label+" 체적", w*d*h)

    def finish(self, expected):
        self.add("객체 구성", " ".join(sorted(self.shapes)), " ".join(sorted(expected)))
        self.add("유효한 단일 입체", sum(i["valid"] for i in self.data["objects"].values()),
                 len(expected), "개")
        self.data["pass"] = all(row["ok"] for row in self.data["metrics"])
        # Tessellate only *after* all exact solid probes. Never read dimensions back from this mesh.
        mesh = self.data["mesh"]
        for key, shape in self.shapes.items():
            if key=="u":  # Verify the distant protected body, leave it outside the display.
                self.data["objects"][key]["triangle_range"] = [len(mesh["f"])]*2
                continue
            topology = MeshPart.meshFromShape(Shape=shape, LinearDeflection=1., AngularDeflection=.15,
                                              Relative=False).Topology
            offset = len(mesh["v"])
            self.data["objects"][key]["triangle_range"] = [len(mesh["f"]), len(mesh["f"])+len(topology[1])]
            mesh["v"].extend([[round(x, 5) for x in point] for point in topology[0]])
            mesh["f"].extend([[offset+i for i in tri] for tri in topology[1]])
        for key, info in self.data["objects"].items():
            if sha256(Path(key+".brep").read_bytes()).hexdigest() != info["sha256"]:
                raise ValueError("readback file changed")
        return self.data


def slabs(values):
    points = sorted(set(values))
    return [(a, b) for a, b in zip(points, points[1:]) if b-a > MATERIAL]


def material_map(shape, axes, classify):
    """For orthogonal shapes, each cell between consecutive breaks has constant occupancy."""
    for face in shape.Faces:
        pts = surface_samples(face)
        spread = widths(pts)
        i = spread.index(min(spread))
        if spread[i] > MATERIAL:
            # Never classify an inclined or curved face using an orthogonal grid.
            return dict(orthogonal=False)
        axes[i].append(pts[0][i])
    axes_x, axes_y, axes_z = axes[0], slabs(axes[1]), slabs(axes[2])
    errors = {"missing": [], "blocked": [], "extra": []}
    count = 0
    sections = []
    for (y0, y1), (z0, z1) in product(axes_y, axes_z):
        y, z = (y0+y1)/2, (z0+z1)/2
        spans = ranges(shape, V(0, y, z), X)
        sections.append(dict(y=y, z=z, material=spans))
        for x0, x1 in slabs(axes_x + [x for pair in spans for x in pair]):
            count += 1
            x = (x0+x1)/2
            should, opening = classify(x,y,z)
            actual = any(a < x < b for a, b in spans)
            if should != actual:
                kind = "missing" if should else "blocked" if opening else "extra"
                errors[kind].append(dict(x=[x0,x1], y=[y0,y1], z=[z0,z1],
                                         mm3=(x1-x0)*(y1-y0)*(z1-z0)))
    return dict(orthogonal=True, cells=count, sections=sections, errors=errors)


def wall(r, case, p):
    shape = r.shapes["o"]
    length, width = p["L"], p["w"]
    # The scorer uses the distances of the outer edges, or the user's two-centre spacing.
    if case == "edge":
        goal = [[1000., 1000.+width], [length-2000., length-1000.]]
    else:
        goal = [[(length-3000.-width)/2, (length-3000.+width)/2],
                [length/2+1000., length/2+2000.]]
    target = [(a+b)/2 for a,b in goal]
    sections = [ranges(shape, V(0, y, 1050), X) for y in (.05, 100., 199.95)]
    actual = sections[1]
    gaps = [[a[1], b[0]] for a, b in zip(actual, actual[1:])]
    centers = [(a+b)/2 for a,b in gaps] if len(gaps)==2 else [None, None]
    sizes = [b-a for a,b in gaps] if len(gaps)==2 else [None, None]
    r.data.update(centers=centers, widths=sizes, gaps=gaps, target_gaps=goal, cuts=sections)
    for label, center, ref in zip(("왼쪽", "오른쪽"), centers, target):
        r.mm(label+" 중심", center, ref)
    for label, size, ref in zip(("왼쪽", "오른쪽"), sizes, (width, 1000)):
        r.mm(label+" 폭", size, ref)
    r.mm("벽 길이", limits(shape)[3]-limits(shape)[0], length)
    r.mm("벽 외곽 최대 오차", mismatch(limits(shape), [0,0,0,length,200,3000]))
    expected = [0., *goal[0], *goal[1], length]
    for label, spans in zip(("앞", "중앙", "뒤"), sections):
        r.mm(label+" 단면 경계 오차", mismatch([x for pair in spans for x in pair], expected))
    for label, center in zip(("왼쪽", "오른쪽"), centers):
        cut = [] if center is None else ranges(shape, V(center,100,0), Z)
        r.mm(label+" 높이", cut[0][0] if len(cut)==1 else None, 2100)
    def occupancy(x,y,z):
        inside = 0 < x < length and 0 < y < 200 and 0 < z < 3000
        opening = inside and z < 2100 and any(a < x < b for a, b in goal)
        return inside and not opening, opening
    axes = [[0., length] + [x for pair in goal for x in pair], [0.,200.], [0.,2100.,3000.]]
    audit = material_map(shape, axes, occupancy)
    r.data["material"] = audit
    r.add("축 직교 평면", int(audit["orthogonal"]), 1)
    if audit["orthogonal"]:
        for category, title in [("blocked", "통로 내 잔류"), ("missing", "누락된 벽체"), ("extra", "외부 잉여")]:
            r.add(title, sum(item["mm3"] for item in audit["errors"][category]), 0, "mm³")
    r.volume("o", "벽 체적", 200.*(length*3000.-(width+1000)*2100.))


def tube(r, p):
    shape = r.shapes["o"]
    R, a = p["R"], p["a"]
    samples = []
    for angle in (15., 45., 75.):
        ray = V(cos(radians(angle)), sin(radians(angle)), 0)
        span = ranges(shape, V(), ray)
        sample = dict(angle=angle, radial=span)
        if len(span) == 2:
            left, right = span
            axis = (left[0]+right[1])/2
            vertical = ranges(shape, ray*axis, Z)
            sample.update(R=axis, outer=(right[1]-left[0])/2, inner=(right[0]-left[1])/2,
                          vertical=vertical, diagonal=ranges(shape,ray*axis,(ray+Z)*(2**-.5)))
            if len(vertical) == 2:
                sample["thickness"] = [b-x for x,b in span+vertical]
        samples.append(sample)
    mid = samples[1]
    r.data["sections"] = samples
    r.mm("경로 반경", mid.get("R"), R)
    r.mm("단면 바깥 반경", mid.get("outer"), a)
    r.mm("단면 안쪽 반경", mid.get("inner"), a-35)
    r.mm("단면 두께", mid.get("thickness", [None])[0], 35)
    for row in samples:
        tag = str(int(row["angle"]))+"°"
        radial = [x for pair in row["radial"] for x in pair]
        vertical = [x for pair in row.get("vertical",[]) for x in pair]
        r.mm(tag+" 수평 단면 경계 오차", mismatch(radial, [R-a, R-a+35, R+a-35, R+a]))
        r.mm(tag+" 수직 단면 경계 오차", mismatch(vertical, [-a, 35-a, a-35, a]))
        diagonal = [x for pair in row.get("diagonal",[]) for x in pair]
        r.mm(tag+" 사선 단면 경계 오차", mismatch(diagonal, [-a, 35-a, a-35, a]))
        r.mm(tag+" 네 방향 두께 오차", mismatch(row.get("thickness", []), [35]*4))
    r.mm("관 외곽 최대 오차", mismatch(limits(shape), [0,0,-a,R+a,R+a,a]))
    # Check the required path between the two end ports, including the regions
    # between the three section planes. A membrane across the bore also hits this arc.
    diag = R*cos(pi/4)
    chord = Part.Arc(V(R,0,0), V(diag,diag,0), V(0,R,0)).toShape()
    obstruction = shape.common(chord)
    r.add("경로 중심선의 잔류 재료", sum(e.Length for e in obstruction.Edges), 0., "mm", MATERIAL)
    r.volume("o", "관 체적", (pi/2)*R*pi*(a*a-(a-35)**2))


def kit(r, p):
    for key, x, label in [("o",0,"첫째"), ("j",1000,"예외"), ("k",2000,"셋째")]:
        w, h = 500 if key=="j" else p["w"], p["h"]
        bounds = limits(r.shapes[key])
        r.mm(label+" 폭", bounds[3]-bounds[0], w)
        r.mm(label+" 높이", bounds[5]-bounds[2], h)
        r.cuboid(key, label, (x,0,0), (w,350,h))


def long_axis(shape):
    """Direction of the longest hull segment. Collinear split vertices have no weight."""
    xy = sorted({(round(pt.Point.x,8),round(pt.Point.y,8)) for pt in shape.Vertexes})
    def half(points):
        out = []
        for x,y in points:
            while len(out)>=2:
                (x0,y0),(x1,y1) = out[-2:]
                if (x1-x0)*(y-y0)-(y1-y0)*(x-x0)>1.e-4:
                    break
                out.pop()
            out.append((x,y))
        return out[:-1]
    hull = half(xy)+half(reversed(xy))
    if len(hull)<3:
        return None
    edges = [(dist(p,q), atan2(q[1]-p[1], q[0]-p[0])) for p,q in zip(hull,hull[1:]+hull[:1])]
    return max(edges)[1] % pi


def frame(r, p):
    shape = r.shapes["o"]
    center = shape.Solids[0].CenterOfMass
    dx, dy = center.x-1000, center.y-800
    a = long_axis(shape)
    # A rectangle has 180° symmetry. For its local offsets choose the measured
    # axis representative nearest the stated rotation and check position too.
    if a is not None:
        a += pi*round((p["angle"]-degrees(a))/180)
    r.add("긴 변 방향", degrees(a) if a is not None else None, p["angle"], "°", ANGLE)
    r.mm("로컬 X 시작", dx*cos(a)+dy*sin(a)-240 if a is not None else None, p["d"])
    r.mm("로컬 Y 시작", dy*cos(a)-dx*sin(a)-110 if a is not None else None, 100)
    angle = radians(p["angle"])
    corners = [(1000+x*cos(angle)-y*sin(angle), 800+x*sin(angle)+y*cos(angle), z)
               for x,y,z in product((p["d"], p["d"]+480), (100,320), (0,400))]
    local = rect_planes(p["d"],100,0,480,220,400)
    def planes(x,y,z):
        return local((x-1000)*cos(angle)+(y-800)*sin(angle),
                     (y-800)*cos(angle)-(x-1000)*sin(angle), z)
    r.mm("월드 경계 오차", boundary_error(shape, corners, planes))
    r.volume("o","회전 부재 체적",480*220*400)


def single_void(spans):
    if len(spans)==2:
        left, right = spans[0][1], spans[1][0]
        return (right+left)/2, right-left
    return None,None


def plate(r, p, notched):
    shape = r.shapes["o"]
    length, radius = p["L"], p["r"]
    center = length/2
    sections = []
    for z in (.05, 60., 119.95):
        x = ranges(shape, V(0,400,z), X)
        y = ranges(shape, V(center,0,z), Y)
        sections.append(dict(z=z, x=x, y=y))
    row = sections[1]
    x,_ = single_void(row["x"])
    y,_ = single_void(row["y"])
    if x is not None:
        y,_ = single_void(ranges(shape, V(x,0,60), Y))
    if y is not None:
        x,_ = single_void(ranges(shape, V(0,y,60), X))
    for axis,direction,origin,target in [("X",X,V(0,y,60) if y is not None else None,center),
                                         ("Y",Y,V(x,0,60) if x is not None else None,400)]:
        loc, diameter = single_void(ranges(shape,origin,direction)) if origin is not None else (None,None)
        r.mm("원공 중심 "+axis, loc, target)
        r.mm("원공 지름 "+axis, diameter, radius*2)
    for s in sections:
        for axis, target in [("x", [0,center-radius,center+radius,length]),
                             ("y", [0,400-radius,400+radius,800])]:
            actual = [x for pair in s[axis] for x in pair]
            r.mm(f"Z={s['z']} {axis.upper()} 경계 오차", mismatch(actual,target))
    cuts = [dict(x=center+i*radius,y=400+j*radius) for i,j in product((-.6,0,.6),repeat=2)]
    for probe in cuts:
        probe["material"] = ranges(shape, V(probe["x"],probe["y"],0), Z)
    r.add("통로에 남은 최대 두께", max(sum(b-a for a,b in c["material"]) for c in cuts),
          0., "mm", MATERIAL)
    # Independently check the full material spans beside the intended bore,
    # including where any prior bore may have remained. No old centre is assumed.
    traces = []
    for fraction in (-.6,0.,.6):
        y = 400+fraction*radius
        half = radius*(1-fraction**2)**.5
        bands = ranges(shape,V(0,y,60),X)
        goal = [[0,center-half],[center+half,length]]
        missing = sum(b-a-sum(max(0,min(b,d)-max(a,c)) for c,d in bands) for a,b in goal)
        traces.append(dict(y=y,material=bands,missing=missing))
        r.mm(f"원공 Y 오프셋 {round(fraction*radius,3)} 경계 오차",
             mismatch([x for pair in bands for x in pair], [0,center-half,center+half,length]))
    r.mm("원공 양측 재료 손실", max(row["missing"] for row in traces))
    notch_x = ranges(shape, V(0,90,60), X)
    notch_y = ranges(shape, V(125,0,60), Y)
    r.mm("모서리 절삭 폭", notch_x[0][0] if len(notch_x)==1 else None, 250 if notched else 0)
    r.mm("모서리 절삭 깊이", notch_y[0][0] if len(notch_y)==1 else None, 180 if notched else 0)
    corner = ranges(shape, V(125,90,0), Z)
    r.add("모서리 잔여 두께", sum(b-a for a,b in corner), 0 if notched else 120, "mm", MATERIAL)
    r.mm("판 외곽 최대 오차", mismatch(limits(shape), [0,0,0,length,800,120]))
    r.volume("o", "판 체적", 120*(800*length-pi*radius**2-(250*180 if notched else 0)))
    r.data.update(sections=sections, bore=cuts, lateral=traces, corner=dict(x=notch_x,y=notch_y,z=corner))


def loft(r, p):
    shape = r.shapes["o"]
    a, h = p["a"], p["h"]
    top = max((v.Point.z for v in shape.Vertexes),default=limits(shape)[5])
    pts = [list(v.Point) for v in shape.Vertexes if abs(v.Point.z-top)<EPS]
    sides = widths(pts) if pts else [None,None,None]
    r.mm("윗면 폭", sides[0], a)
    r.mm("윗면 깊이", sides[1], a)
    r.mm("윗면 높이", top, h)
    corners = [(400+x*w/2,400+y*w/2,z) for w,z in [(800,0),(a,h)] for x,y in product((-1,1),repeat=2)]
    def planes(x,y,z):
        half = 400+(a-800)*z/(2*h)
        return (half+x-400, half+400-x, half+y-400, half+400-y, z, h-z)
    r.mm("뿔대 경계 오차", boundary_error(shape,corners,planes))
    rows = []
    for ratio in (.25,.5,.75):
        z = ratio*h
        half = (800*(1-ratio)+a*ratio)/2
        row = dict(z=z,x=ranges(shape,V(0,400,z),X),y=ranges(shape,V(400,0,z),Y))
        rows.append(row)
        for axis in ("x","y"):
            actual = [x for pair in row[axis] for x in pair]
            r.mm(f"높이 {ratio:.0%} {axis.upper()} 경계 오차", mismatch(actual,[400-half,400+half]))
    r.data["sections"] = rows
    r.volume("o","뿔대 체적", h*(800**2+800*a+a**2)/3)


def cylinder(r, radius, height, pocket=False):
    shape = r.shapes["o"]
    bounds = limits(shape)
    r.mm("원통 높이", bounds[5]-bounds[2], height)
    r.mm("원통 외곽 오차", mismatch(bounds,[-radius,-radius,0,radius,radius,height]))
    probes = []
    outer = [-radius, radius]
    ring = [-radius, 60-radius, radius-60, radius]
    levels = [height*.25,height*.75] if not pocket else [45, 90+(height-90)/2, height-.05]
    for z in levels:
        target = ring if pocket and z>90 else outer
        for angle in (0,45,90,135):
            axis = V(cos(radians(angle)),sin(radians(angle)),0)
            spans = ranges(shape,V(0,0,z),axis)
            actual = [x for pair in spans for x in pair]
            probes.append(dict(z=z,angle=angle,material=spans,error=mismatch(actual,target)))
    mid = probes[4]["material"]
    diameter = mid[-1][-1]-mid[0][0] if mid else None
    r.mm("원통 바깥 반경", diameter/2 if diameter is not None else None, radius)
    r.mm("원통 단면 경계 오차", max(q["error"] for q in probes)
         if all(q["error"] is not None for q in probes) else None)
    volume = pi*radius**2*height
    r.data["diameters"] = probes
    if pocket:
        inside = radius-60.
        edge_widths = [b-a for q in probes[4:] for a,b in q["material"]]
        r.mm("포켓 반경", (mid[1][0]-mid[0][1])/2 if len(mid)==2 else None, inside)
        r.mm("측벽 두께", mid[0][1]-mid[0][0] if len(mid)==2 else None, 60)
        r.mm("측벽 두께 최대 오차", mismatch(edge_widths,[60]*16))
        floor = []
        for x,y in ((0,0),(.75,0),(-.75,0),(0,.75),(0,-.75)):
            spans = ranges(shape,V(x*inside,y*inside,0),Z)
            floor.append(dict(x=x*inside,y=y*inside,material=spans))
        core = floor[0]["material"]
        r.mm("바닥 두께", core[0][1]-core[0][0] if len(core)==1 else None, 90)
        deviations = [mismatch([x for pair in q["material"] for x in pair],[0,90]) for q in floor]
        r.mm("바닥 및 상부 개방 오차", max(deviations) if None not in deviations else None)
        r.data["floor"] = floor
        volume -= pi*inside**2*(height-90)
    r.volume("o","원통 체적",volume)


def pedestal(r, case, p):
    radius, w = p["R"], p["w"]
    plate = limits(r.shapes["j"])
    body = limits(r.shapes["o"])
    start = -radius if case=="flush" else -w/2
    r.mm("상판 왼쪽 X",plate[0],start)
    r.mm("상판 중심 X",(plate[0]+plate[3])/2,start+w/2)
    r.mm("상판 폭",plate[3]-plate[0],w)
    r.mm("받침과 상판의 수직 간격",plate[2]-body[5],0)
    r.cuboid("j","상판",(start,-100,400),(w,200,60))
    cylinder(r, radius, 400)


def tee(r, p):
    W,H = p["W"],p["H"]
    shape = r.shapes["o"]
    flange = ranges(shape,V(0,150,H-50),X)
    web = ranges(shape,V(0,150,(H-100)/2),X)
    right = ranges(shape,V((W/2+90)/2,150,0),Z)
    r.mm("플랜지 폭",flange[0][1]-flange[0][0] if len(flange)==1 else None,W)
    r.mm("전체 높이",limits(shape)[5]-limits(shape)[2],H)
    r.mm("웨브 폭",web[0][1]-web[0][0] if len(web)==1 else None,180)
    r.mm("플랜지 두께",right[0][1]-right[0][0] if len(right)==1 else None,100)
    def occupancy(x,y,z):
        inside = 0<y<300 and 0<z<H and abs(x)<(90 if z<H-100 else W/2)
        return inside,False
    audit = material_map(shape,[[-W/2,-90,90,W/2],[0,300],[0,H-100,H]],occupancy)
    r.data["material"] = audit
    r.add("축 직교 평면", int(audit["orthogonal"]), 1)
    if audit["orthogonal"]:
        for key,label in (("missing","부재 누락"), ("extra","부재 초과")):
            r.add(label,sum(item["mm3"] for item in audit["errors"][key]),0,"mm³")
    r.volume("o","T 단면 부재 체적",300*(W*100+180*(H-100)))


def steps(r, p):
    w,h = p["w"], p["h"]
    prior = None
    for i,key in enumerate(("o","j","k")):
        bb = limits(r.shapes[key])
        tag = str(i+1)+"단 "
        r.mm(tag+"폭", bb[3]-bb[0], w)
        r.mm(tag+"상단 높이",bb[5], (i+1)*h)
        if prior:
            r.mm(tag+"앞 단과의 간격", bb[0]-prior[3], 0)
            r.mm(tag+"높이 차", bb[5]-prior[5], h)
        r.cuboid(key,tag.strip(),(i*w,0,0),(w,600,(i+1)*h))
        prior=bb


def main():
    task = json.loads(Path("expected.json").read_bytes())
    case, params = task["case"], task["p"]
    r = Record()
    required = {"o","u"}
    if case in ("kit","steps"):
        required.update(("j","k"))
    if case in ("flush","center"):
        required.add("j")
    if case in ("edge","mid","kit","tube","frame","notch","loft","flush","center","tee","sleeve","steps","pilot"):
        if required.issubset(r.shapes):
            if case in ("edge","mid"):
                wall(r, case, params)
            elif case=="kit":
                kit(r, params)
            elif case=="tube":
                tube(r, params)
            elif case=="notch":
                plate(r, params, True)
            elif case=="loft":
                loft(r, params)
            elif case in ("flush","center"):
                pedestal(r, case, params)
            elif case=="tee":
                tee(r, params)
            elif case=="sleeve":
                cylinder(r, params["R"], params["h"], pocket=True)
            elif case=="steps":
                steps(r, params)
            elif case=="pilot":
                cylinder(r, params["s"]/3, params["z"])
            else:
                frame(r, params)
    else:
        raise ValueError("Unknown assessment")
    if "u" in r.shapes:
        r.cuboid("u", "보존 객체", (-3000,-1600,0), (200,150,300))
    with Path("observation.json").open("x",encoding="utf-8") as out:
        json.dump(r.finish(required), out, ensure_ascii=False, allow_nan=False, separators=(",",":"))


if __name__ == "__main__":
    main()
