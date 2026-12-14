"""Fresh readback of BREP files only. Targets come from the study's scoring side."""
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


def vertex_error(shape, expected):
    """Both nearest-neighbour directions. Extra extreme points cannot be ignored."""
    actual = [list(pt.Point) for pt in shape.Vertexes]
    if not actual:
        return None
    return max(min(dist(src, dst) for dst in right)
               for left, right in ((actual, expected), (expected, actual)) for src in left)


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
            valid = (shape.isValid() and len(shape.Solids) == 1 and shape.Solids[0].isClosed()
                     and shape.Volume > 0)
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
        self.mm(label+" 꼭짓점 오차", vertex_error(shape, corners))
        self.volume(key, label+" 체적", w*d*h)

    def finish(self, expected):
        self.add("객체 구성", " ".join(sorted(self.shapes)), " ".join(sorted(expected)))
        self.add("유효한 단일 입체", sum(i["valid"] for i in self.data["objects"].values()),
                 len(expected), "개")
        self.data["pass"] = all(row["ok"] for row in self.data["metrics"])
        # Tessellate only *after* all exact solid probes. Never read dimensions back from this mesh.
        mesh = self.data["mesh"]
        for key, shape in self.shapes.items():
            topology = MeshPart.meshFromShape(Shape=shape, LinearDeflection=1., AngularDeflection=.15,
                                              Relative=False).Topology
            offset = len(mesh["v"])
            self.data["objects"][key]["triangle_range"] = [len(mesh["f"]), len(mesh["f"])+len(topology[1])]
            mesh["v"].extend([[round(x, 5) for x in point] for point in topology[0]])
            mesh["f"].extend([[offset+i for i in tri] for tri in topology[1]])
            if sha256(Path(key+".brep").read_bytes()).hexdigest() != self.data["objects"][key]["sha256"]:
                raise ValueError("readback file changed")
        return self.data


def slabs(values):
    points = sorted(set(values))
    return [(a, b) for a, b in zip(points, points[1:]) if b-a > MATERIAL]


def material_map(shape, length, gaps):
    """For orthogonal walls each cell between consecutive breaks has constant occupancy."""
    pts = [v.Point for v in shape.Vertexes]
    planar = all(isinstance(face.Surface, Part.Plane) and
                 max(map(abs, face.normalAt(0., 0.))) > 1.-1.e-10 for face in shape.Faces)
    axes_y = slabs([0., 200.] + [p.y for p in pts])
    axes_z = slabs([0., 2100., 3000.] + [p.z for p in pts])
    axes_x = [0., length] + [x for pair in gaps for x in pair] + [p.x for p in pts]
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
            inside = 0 < x < length and 0 < y < 200 and 0 < z < 3000
            opening = inside and z < 2100 and any(a < x < b for a, b in gaps)
            should = inside and not opening
            actual = any(a < x < b for a, b in spans)
            if should != actual:
                kind = "missing" if should else "blocked" if opening else "extra"
                errors[kind].append(dict(x=[x0,x1], y=[y0,y1], z=[z0,z1],
                                         mm3=(x1-x0)*(y1-y0)*(z1-z0)))
    return dict(orthogonal=planar, cells=count, sections=sections, errors=errors)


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
    audit = material_map(shape, length, goal)
    r.data["material"] = audit
    r.add("축 직교 평면", int(audit["orthogonal"]), 1)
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
                          vertical=vertical)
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
        size = widths([list(pt.Point) for pt in r.shapes[key].Vertexes])
        r.mm(label+" 폭", size[0], w)
        r.mm(label+" 높이", size[2], h)
        r.cuboid(key, label, (x,0,0), (w,350,h))


def frame(r, p):
    shape = r.shapes["o"]
    # Infer the long axis directly from the distribution of final box vertices.
    # Part.read can return the generic Shape wrapper. Read the sole typed solid.
    center = shape.Solids[0].CenterOfMass
    xy = [(pt.Point.x-center.x, pt.Point.y-center.y) for pt in shape.Vertexes]
    a = atan2(2*sum(x*y for x,y in xy), sum(x*x-y*y for x,y in xy))/2 % pi
    dx, dy = center.x-1000, center.y-800
    r.add("긴 변 방향", degrees(a), p["angle"], "°", ANGLE)
    r.mm("로컬 X 시작", dx*cos(a)+dy*sin(a)-240, p["d"])
    r.mm("로컬 Y 시작", dy*cos(a)-dx*sin(a)-110, 100)
    angle = radians(p["angle"])
    corners = [(1000+x*cos(angle)-y*sin(angle), 800+x*sin(angle)+y*cos(angle), z)
               for x,y,z in product((p["d"], p["d"]+480), (100,320), (0,400))]
    r.mm("월드 꼭짓점 오차", vertex_error(shape, corners))
    r.volume("o","회전 부재 체적",480*220*400)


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
    for axis, target in [("x",center), ("y",400)]:
        bands = row[axis]
        ends = [bands[0][1], bands[1][0]] if len(bands)==2 else None
        r.mm("원공 중심 "+axis.upper(), sum(ends)/2 if ends else None, target)
        r.mm("원공 지름 "+axis.upper(), ends[1]-ends[0] if ends else None, radius*2)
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
    # For the two lengths the bore centers are 400 mm apart, exceeding the maximum diameter.
    old = [dict(x=x,material=ranges(shape,V(x,400,0),Z)) for x in (1200,1600)
           if abs(x-center)>radius]
    r.add("다른 길이의 구멍 자리 손실", max((120.-sum(b-a for a,b in c["material"])
                                           for c in old),default=0.), 0., "mm", MATERIAL)
    notch_x = ranges(shape, V(0,90,60), X)
    notch_y = ranges(shape, V(125,0,60), Y)
    r.mm("모서리 절삭 폭", notch_x[0][0] if len(notch_x)==1 else None, 250 if notched else 0)
    r.mm("모서리 절삭 깊이", notch_y[0][0] if len(notch_y)==1 else None, 180 if notched else 0)
    corner = ranges(shape, V(125,90,0), Z)
    r.add("모서리 잔여 두께", sum(b-a for a,b in corner), 0 if notched else 120, "mm", MATERIAL)
    r.mm("판 외곽 최대 오차", mismatch(limits(shape), [0,0,0,length,800,120]))
    r.volume("o", "판 체적", 120*(800*length-pi*radius**2-(250*180 if notched else 0)))
    r.data.update(sections=sections, bore=cuts, other_center=old, corner=dict(x=notch_x,y=notch_y,z=corner))


def loft(r, p):
    shape = r.shapes["o"]
    a, h = p["a"], p["h"]
    top = limits(shape)[5]
    pts = [list(v.Point) for v in shape.Vertexes if abs(v.Point.z-top)<EPS]
    sides = widths(pts) if pts else [None,None,None]
    r.mm("윗면 폭", sides[0], a)
    r.mm("윗면 깊이", sides[1], a)
    r.mm("윗면 높이", top, h)
    corners = [(400+x*w/2,400+y*w/2,z) for w,z in [(800,0),(a,h)] for x,y in product((-1,1),repeat=2)]
    r.mm("양 끝 꼭짓점 오차", vertex_error(shape,corners))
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


def main():
    task = json.loads(Path("expected.json").read_bytes())
    case, params = task["case"], task["p"]
    r = Record()
    required = {"o","u"}
    if case=="kit":
        required.update(("j","k"))
    if case in ("edge","mid","kit","tube","frame","plain","notch","loft"):
        if required.issubset(r.shapes):
            if case in ("edge","mid"):
                wall(r, case, params)
            elif case=="kit":
                kit(r, params)
            elif case=="tube":
                tube(r, params)
            elif case in ("plain","notch"):
                plate(r, params, case=="notch")
            elif case=="loft":
                loft(r, params)
            else:
                frame(r, params)
    else:
        raise ValueError("Unknown assessment")
    if "u" in r.shapes:
        r.cuboid("u", "보존 객체", (-500,-450,0), (200,150,300))
    with Path("observation.json").open("x",encoding="utf-8") as out:
        json.dump(r.finish(required), out, ensure_ascii=False, allow_nan=False, separators=(",",":"))


if __name__ == "__main__":
    main()
