"""One-dimensional paper model in mm. No CAD, IFC, scene, mesh, or code execution."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
lab = root / "runtime/foundations/01/paper"


def construct(kind, policy):
    if kind == "wall":
        data = {"W.start": 0, "W.end": 6000, "O.width":1000}
        a,b,width="W.start","W.end","O.width"
    else:
        data = {"C1.origin":-100, "C2.origin":5900, "C1.width":200, "C2.width":200, "S.width":600}
        a,b,width="C1.axis","C2.axis","S.width"
        for prefix in ("C1","C2"):
            data[prefix+".axis"]=["+",prefix+".origin",["half",prefix+".width"]]
    data["center"]=["+",a,3000] if policy=="A" else ["half",["+",a,b]]
    data["left"]=["-","center",["half",width]]
    data["right"]=["+","left",width]
    return data


def resolve(data):
    path=set()
    visited=[]
    def value(expr):
        if type(expr) in (int,float):
            return expr
        if isinstance(expr,str):
            if expr in path:
                raise ValueError("dependency cycle")
            path.add(expr)
            v=value(data[expr])
            path.remove(expr)
            if expr not in visited:
                visited.append(expr)
            return v
        op,*args=expr
        if op=="half" and len(args)==1:
            return value(args[0])/2
        if op in ("+","-") and len(args)==2:
            x,y=map(value,args)
            return x+y if op=="+" else x-y
        raise ValueError("invalid operator")
    return dict(center=value("center"),span=[value("left"),value("right")],read=visited)


def change(data, end):
    key="W.end" if "W.end" in data else "C2.origin"
    data[key]=end if key=="W.end" else end-data["C2.width"]/2
    return resolve(data)


def audit():
    lab.mkdir(exist_ok=True,parents=True)
    records={}
    for kind in ("wall","sign"):
        for mode in ("A","B"):
            doc=construct(kind,mode)
            initial=resolve(doc)
            ten=change(doc,10000)
            frozen=json.dumps(doc,sort_keys=True).encode()
            # The child receives no design policy or text. Only the saved document and the new end.
            def load_and_edit(data, end):
                cmd=[sys.executable,"-I","-B",str(Path(__file__).resolve()),str(end)]
                return json.loads(subprocess.check_output(cmd,input=data))
            reopened,eight=load_and_edit(frozen,8000)
            assert reopened==ten
            seq=[initial,ten,reopened,eight]
            assert [r["center"] for r in seq]==([3000]*4 if mode=="A" else [3000,5000,5000,4000])
            if kind=="wall":
                assert [r["span"] for r in seq]==([[2500,3500]]*4 if mode=="A" else
                                                 [[2500,3500],[4500,5500],[4500,5500],[3500,4500]])
            record=dict(sequence=seq,stored=doc,sha256=hashlib.sha256(frozen).hexdigest())
            if mode=="B":
                numeric=dict(doc,center=ten["center"])
                unbound=load_and_edit(json.dumps(numeric).encode(),12000)
                assert [t["center"] for t in unbound]==[5000,5000]
                record["unbound"]=unbound
            records[kind+"_"+mode]=record
    # Adversarial controls must not silently use the last answer.
    for patch,exc in [({"center":"left"}, ValueError),({"center":"missing"},KeyError)]:
        try:
            resolve(dict(construct("wall","B"),**patch))
        except exc:
            continue
        raise AssertionError("invalid relation accepted")
    payload=json.dumps(records,ensure_ascii=False,indent=2).encode()
    target=lab/"arithmetic.json"
    if target.exists():
        assert target.read_bytes()==payload
    else:
        with target.open("xb") as file:
            file.write(payload)
    print({k:[item["center"] for item in v["sequence"]] for k,v in records.items()})


if __name__=="__main__":
    if len(sys.argv)==1:
        audit()
    else:
        obj=json.load(sys.stdin)
        print(json.dumps([resolve(obj),change(obj,int(sys.argv[1]))]))
