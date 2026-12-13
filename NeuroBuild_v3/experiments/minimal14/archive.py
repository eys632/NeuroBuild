"""Measure each archived experiment 13 candidate once; no scores or caller-designed probes."""
from hashlib import sha256
import json
from pathlib import Path
from time import monotonic
from . import physics

ROOT=Path(__file__).resolve().parents[2]
OLD=ROOT/"runtime/generalization/experiment13"
LAB=OLD.parent/"experiment14"
OUT=LAB/"measurements"


def read(p):
    return json.loads(p.read_bytes())


def digest(blob):
    return sha256(blob).hexdigest()


def once(p,value):
    if p.exists():
        if read(p)!=value:
            raise RuntimeError("Archived observation changed "+p.name)
        return
    with p.open("x",encoding="utf8",newline="\n") as stream:
        json.dump(value,stream,ensure_ascii=False,allow_nan=False,indent=2)


def sources():
    files=[Path(__file__).resolve(),physics.HERE/"physics.py",physics.HERE/"physics_guest.py",
           physics.base._HERE/"physics.py",physics.base._HERE/"physics_guest.py",
           ROOT/"backend/quality_probes/open_delta.py"]
    return {p.relative_to(ROOT).as_posix():digest(p.read_bytes()) for p in files}


def candidates():
    frozen=read(OLD/"frozen.json")
    raw=(OLD/"base.ifc").read_bytes()
    assert digest(raw)==frozen["inputs"]["sha256"]
    seen={}
    for job in frozen["order"]:
        row=read(OLD/"jobs"/job["job_id"]/"result.json")
        assert row["input_sha256"]==digest(raw)
        for rec in row["attempts"]:
            key=rec.get("candidate_sha256")
            if not key:
                continue
            view=job["key"]+"-"+str(rec["attempt"])
            cand=(OLD/"views"/view/"candidate.ifc").read_bytes()
            assert key==digest(cand) and rec["runner"]["verification"]["status"]=="passed"
            assert not rec["runner"]["resource_violation"]
            binding=dict(request=row["request"],selection=row["selected_ids"])
            if key in seen:
                if seen[key]!=binding:
                    raise RuntimeError("Multiple requests per candidate require separate bindings")
                continue
            seen[key]=binding
            yield raw,cand,binding["selection"]


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    hashes=sources()
    started=monotonic()
    entries=list(candidates())
    once(LAB/"measurement-sources.json",dict(sources=hashes,queries=[],count=len(entries),
         inputs=[dict(base=digest(raw),candidate=digest(cand),selection=ids) for raw,cand,ids in entries]))
    total_ms=0
    locations=[]
    for i,(raw,cand,ids) in enumerate(entries,1):
        assert sources()==hashes
        path=OUT/(digest(cand)+".json")
        if not path.is_file():
            once(path,physics.measure(raw,cand,ids,[]))
        row=read(path)
        assert row["candidate_sha256"]==digest(cand) and row["input_sha256"]==digest(raw)
        assert not row["details"]["candidate"]["queries"]
        locations.extend(row["job_ids"])
        total_ms+=sum(row["details"][k]["duration_ms"] for k in ("original","candidate"))
        print(i,digest(cand),row["extra"]["unknown"],flush=True)
    assert len(locations)==len(set(locations))==2*len(entries)
    once(LAB/"measurement-summary.json",dict(count=len(entries),vm_jobs=len(locations),
        vm_ms=total_ms,files={p.name:digest(p.read_bytes()) for p in OUT.glob("*.json")}))
    print("done",len(entries),"VM-ms",total_ms,"elapsed",round(monotonic()-started,2))


if __name__=="__main__":
    main()
