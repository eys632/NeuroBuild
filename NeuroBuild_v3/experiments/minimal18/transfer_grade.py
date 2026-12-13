# Post-seal only. Inputs are independently extracted VM facts, not the online
# interpretation, trial arguments, user code, option names or exemplar IFC.
from shapely.geometry import Polygon
from itertools import permutations

def eq(a,b,tol=.0005):
    return abs(a-b)<=tol


def near(a,b):
    return len(a)==len(b) and all(eq(u,v) for u,v in zip(a,b))


def xy(o):
    return [(u+v)*.5 for u,v in zip(o["min"][:2],o["max"][:2])]


def dims(o):
    return [v-u for u,v in zip(o["min"],o["max"])]


def box(o,d):
    return bool(o.get("box_faces") and near(dims(o),d) and abs(o["volume"]-prod(dims(o)))<=1e-7)


def rests(o,support):
    area=o.get("foot_m2",0)
    return area>0 and abs(o.get("contact_m2",{}).get(support,0)-area)<=1e-7


def assignment(ids):
    # A single mapping has to witness all attributes, supports and relations.
    a = now[ids[0]]
    p = xy(a)
    req = {}
    facts = {"order":list(ids),"xy":[xy(now[i]) for i in ids],"dimensions":[dims(now[i]) for i in ids],
             "support_m2":[now[i]["contact_m2"] for i in ids]}
    if key in ("F3","F4"):
        b = now[ids[1]]
        profile=b.get("profile") or {}
        q = profile.get("xy",[])
        dy = 1.4 if key=="F3" else -1.4
        facts.update(profile=profile,center_vector=[y-x for x,y in zip(p,q)])
        req.update(box=box(a,[.5,.6,.3]),anchor=near(p,[0,-1]),
                   cylinder=bool(near(profile.get("radius_ends",[]),[.18,.18]) and
                                 profile.get("sides",0)>=16 and profile.get("compactness",0)>=.98
                                 and b.get("equal_projection") and profile.get("filled")
                                 and profile.get("prismatic_sides")),
                   height=eq(dims(b)[2],.75),relative_vector=near(q,[p[0],p[1]+dy]),
                   floor_contacts=rests(a,FLOOR) and rests(b,FLOOR))
    elif key in ("F7","F8"):
        ref=now.get(BENCH)
        req.update(box=box(a,[.5,.4,.6]),floor_contact=rests(a,FLOOR),
                   requested_ifc=a["kind"]=="IfcFurniture",reference=bool(ref))
        if ref:
            facts.update(center_x=p[0]-xy(ref)[0],signed_gap=a["max"][0]-ref["min"][0],
                         y_difference=p[1]-xy(ref)[1])
            req.update(y_align=eq(facts["y_difference"],0),
                       offset=eq(facts["center_x" if key=="F7" else "signed_gap"],-1.1))
    elif key in ("F9","F10"):
        b = now[ids[1]]
        air = b["min"][2]-a["max"][2]
        facts.update(gap=air)
        req.update(lower_box=box(a,[.8,.6,.4]),upper_box=box(b,[.3,.2,.1]),
                   floor=rests(a,FLOOR),anchor=near(p,[3,-2]),alignment=near(p,xy(b)),
                   support_or_gap=rests(b,ids[0]) if key=="F9" else eq(air,.1))
    elif key in ("F11","F12"):
        raw=a.get("outline",[])
        actual=Polygon(raw) if len(raw)>=4 else Polygon()
        target=Polygon([(3,2),(3.8 if key=="F11" else 2.2,2),(3,1.5)])
        profile=a.get("profile") or {}
        facts.update(outline=raw,profile_error=target.symmetric_difference(actual).area)
        req.update(height=eq(dims(a)[2],.35),floor_contact=rests(a,FLOOR),
                   profile=facts["profile_error"]<=1e-5,
                   extruded=bool(a.get("equal_projection") and profile.get("filled")
                                 and profile.get("prismatic_sides")))
    return req,facts


prev,now=original["items"],m["items"]
added=sorted(now.keys()-prev.keys())
move={ "F1":BENCH,"F2":TABLE,"F5":TABLE,"F6":TABLE,"F7":BENCH,"F8":BENCH }.get(key)
rename=key in ("F1","F2")
count=0 if key in ("F1","F2","F5","F6") else 2 if key in ("F3","F4","F9","F10") else 1
required=dict(schema_units=original["scale"]==m["scale"] and original["schema"]==m["schema"],
              count=len(added)==count,existing_ids=prev.keys()<=now.keys(),
              protected=all(k in now and all(v[t]==now[k][t] for t in
                          ("matrix","name","triangle_hash","world","storey","kind"))
                          for k,v in prev.items() if k!=move),
              closed_elements=all(now[i]["closed"] and now[i]["element"] for i in added),
              same_storey=all(now[i]["storey"]==prev[TABLE]["storey"] for i in added),
              no_interference=all(not now[i]["intrusion"] for i in added+([move] if move in now else [])))
extra=set(m["roots"])-set(original["roots"])
conservative=dict(protected_graph=original["scope"]==m["scope"] and not m["corrected_prior_links"],
    warnings_absent=not m["warnings"],
    same_roots=all(m["roots"].get(k)==v for k,v in original["roots"].items()) and
        all(m["roots"][i]=="IfcRelContainedInSpatialStructure" for i in extra-set(added)))
values={"added":added,"interference":{i:now[i]["intrusion"] for i in now if now[i]["intrusion"]}}
if move and move in now:
    a,b=prev[move],now[move]
    worlds=xy(a)+[a["min"][2]],xy(b)+[b["min"][2]]
    actual=[x-y for x,y in zip(worlds[1],worlds[0])]
    shifts=[v[3]-u[3] for u,v in zip(a["matrix"][:3],b["matrix"][:3])]
    target=([0,.42,0] if rename else [-.55*r[0] for r in a["matrix"][:3]] if key=="F5"
            else [-.55,0,0] if key=="F6" else [.3,0,0])
    values.update(moved=move,target_world_delta=target,center_delta=actual,placement_delta=shifts,
                  name_after=b["name"],name_before=a["name"])
    required.update(shift=near(actual,target) and near(shifts,target),
                    orientation=all(u[:3]==v[:3] for u,v in zip(a["matrix"],b["matrix"])),
                    rigid=a["local"]==b["local"] and a["closed"]==b["closed"],
                    classes_and_storeys=all(a[t]==b[t] for t in ("kind","storey")),
                    names_held=b["name"]==("EastWing" if rename else a["name"]))
if added and len(added)==count:
    alternatives=[assignment(perm) for perm in permutations(added)]
    witness,trace=max(alternatives,key=lambda p:sum(p[0].values()))
    # The best partial witness is explanatory only. Never combine checks across permutations.
    required.update(witness)
    values.update(mapping=trace,alternatives=[dict(order=t["order"],checks=r) for r,t in alternatives])
outcome="failed" if not all(required.values()) else "unverified" if not all(conservative.values()) else "met"
checks=dict(required=required,conservative=conservative,values=values,
            outcome=outcome,added=added,unmet=dict(explicit=[k for k,v in required.items() if not v],
            unverified=[k for k,v in conservative.items() if not v]))
