"""Independent request audit after sealing. No execution code imports this module.

These annotations compare study inputs to public, structured proposals and grants.
They do not grade executed IFCs. A missing structured binding may still be satisfied
by a design. Defaults and non-quantifiable facts remain visible for manual review.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
import re

from . import intent, transfer
from .protocol import LAB, digest, fingerprint, read, write
from .transfer import require


def sources():
    transfer.check()
    main=read(LAB/"inputs.json")
    specs={str(i):dict(row,sha256=main["sha256"]) for i,row in enumerate(main["jobs"],1)}
    specs.update({s["key"]:s for s in read(LAB/"transfer/inputs.json")["jobs"]})
    truth=read(LAB/"transfer/truth.json")
    require(specs.keys()==truth.keys(),"request audit scope")
    return specs,truth


def literal(text,words,n=0):
    starts=[m.start() for m in re.finditer(re.escape(words),text)]
    require(len(starts)>n,"unexpected input annotation "+words)
    return [starts[n],starts[n]+len(words)]


def expected(case,text,truth):
    """Independent SI annotations, including duplicate values in different clauses."""
    rows=[]
    semantic=[]
    facts=truth["facts"]

    def add(key,src,owner,metric,value,unit="m",axis=None,frame="world",n=0,**extra):
        span=literal(text,src,n)
        if unit=="m" and not isinstance(value,list):
            value=[value]
        rows.append(dict(id=key,literal=src,span=span,
                         target=dict(subject=owner,metric=metric,expected=value,
                                     unit=unit,axis=axis,frame=frame,**extra)))
    for f in facts:
        k,v,s=f["kind"],f["value"],f["subject"]
        if k=="delta":
            i,=[i for i,a in enumerate(v) if a]
            src={"4":"65cm","T1":"350 mm","R1":"40 cm","N3":"28 cm","N4":"28 cm"}.get(case,"30 cm")
            add(k,src,s,"displacement",v[i],axis="XYZ"[i],frame=f["frame"])
        elif k=="name":
            extra={}
            if case=="T3":
                extra["reference"],=[o for o in truth["allowed"] if o!=s]
            add(k+s,"맞바꿔" if case=="T3" else v,s,k,v,"text",frame="intrinsic",**extra)
        elif k in ("radius","diameter"):
            add(k,"20cm" if case=="5" else "30 cm",s,k,v,frame="intrinsic",n=int(case!="5"))
        elif k=="height":
            add(k,"90cm" if case=="5" else "60 cm",s,k,v)
        elif k=="centers":
            for j,point in enumerate(v):
                add(k+str(j),("(2.8, -1.6)m","(4.4, -1.6)m")[j],s,"center",point,axis="XY")
        elif k=="xy":
            add(k,"(0, -2) m" if case=="T4" else "(0, -1) m",s,"center",v,axis="XY")
        elif k=="dimensions" and case=="T2":
            for src,metric,x in zip(("40 cm","20 cm","10 cm"),("width","depth","height"),v,strict=True):
                add(metric,src,s,metric,x)
        elif k=="dimensions":
            add(s,"1.2 × 0.8 × 0.3 m" if s=="lower" else "0.6 × 0.4 × 0.2 m",s,"size",v)
        elif k=="relative_x":
            add(k,"20 cm",s,"displacement",v,axis="X",reference="lower")
        elif k=="signed_face_gap_x":
            add(k,"80 cm",s,"gap",abs(v),axis="X",direction=1 if v>0 else -1,reference=truth["reference"][0])
        else:
            semantic.append(f)
    if case in {"5","T4","N5","N6","T2"}:
        two=case in {"5","T4"}
        add("count","두 개" if two else "하나","new","count",2 if two else 1,"count",frame="intrinsic")
    return rows,semantic


def equal(a,b):
    if isinstance(a,list) and isinstance(b,list):
        return len(a)==len(b) and all(equal(x,y) for x,y in zip(a,b))
    if type(a) in (int,float) and type(b) in (int,float):
        return math.isclose(a,b,rel_tol=0,abs_tol=1e-10)
    return a==b and type(a) is type(b)


def quoted(text,r):
    span=r.get("span")
    return bool(isinstance(span,list) and len(span)==2 and all(type(i) is int for i in span)
                and 0<=span[0]<span[1]<=len(text) and text[slice(*span)]==r.get("quote"))


def bindings(case,text,truth,actual):
    gold,semantic=expected(case,text,truth)
    unused=set(range(len(actual)))
    details=[]
    for item in gold:
        target=item["target"]
        a,b=item["span"]
        matches=[]
        for i in sorted(unused):
            r=actual[i]
            if not quoted(text,r) or not (r["span"][0]<=a and b<=r["span"][1]):
                continue
            if target["unit"]=="m":
                if r.get("quantity_span")!=[a,b] or r.get("literal")!=item["literal"]:
                    continue
            elif target["metric"]!=r.get("metric") or target["subject"]!=r.get("subject"):
                continue
            wrong=[k for k,v in target.items() if not equal(r.get(k),v)]
            matches.append((len(wrong),i,wrong))
        if not matches:
            details.append(dict(item,status="missing",index=None,wrong=[]))
            continue
        _,i,wrong=min(matches)
        unused.remove(i)
        details.append(dict(item,status="wrong" if wrong else "bound",index=i,wrong=wrong))
    extras=[dict(index=i,requirement=actual[i],traceable=quoted(text,actual[i])) for i in sorted(unused)]
    return dict(bindings=details,extra_requirements=extras,semantic_manual=semantic,
                invalid_quotes=[i for i,r in enumerate(actual) if not quoted(text,r)])


def proposed_bindings(spec,doc,details,offered=None):
    """Raw model hints versus a separate physical annotation at the same text span.

    Only borrow the token IDs shown in the prompt. The expected target and
    quantity at that span come from the pre-defined independent table.
    """
    suggestions=doc.get("proposal",{}).get("quantities",[])
    ids=spec["selected_ids"]
    slots={f"S{i}":k for i,k in enumerate(ids)}
    tokens=offered if offered is not None else intent.quantities(spec["request"])
    used=set()
    rows=[]
    for item in details:
        target=item["target"]
        if target["unit"]!="m":
            continue
        token=next((k for k,r in tokens.items() if r["span"]==item["span"]),None)
        matches=[i for i,s in enumerate(suggestions) if token and s["token"]==token]
        used.update(matches)
        row=dict(token=token,id=item["id"],indices=matches,after=item["status"],wrong=[])
        rows.append(row)
        if not token:
            row["status"]="not_offered"
        elif not matches:
            row["status"]="omitted"
        elif len(matches)>1:
            row["status"]="multiple"
        else:
            p=suggestions[matches[0]]
            fields=dict(subject=slots.get(p["subject"],p["subject"]),axis=None if p["axis"]=="none" else p["axis"],
                        frame=p["frame"],metric=p["metric"])
            # The response contract only offers "new". It cannot uniquely name
            # members of a new multi-element group. Retain this as a limitation.
            generic=target["subject"] not in ids and target["subject"]!="new"
            row["wrong"]=[f for f,v in fields.items() if v!=("new" if f=="subject" and generic else target[f])]
            row["status"]="wrong" if row["wrong"] else "generic" if generic else "bound"
    return dict(rows=rows,proposals=suggestions,extra=[i for i in range(len(suggestions)) if i not in used])


def changes(case,spec,truth,doc):
    """Separate proposed edits, issued grants and uncertainties, including additions."""
    ids=spec["selected_ids"]
    slots={f"S{i}":k for i,k in enumerate(ids)}
    proposal=doc.get("proposal") or {}
    expected_pairs={(uid,key) for uid,fields in truth["allowed"].items() for key in fields}
    addition=("new","add")
    if truth["new"]:
        expected_pairs.add(addition)
    proposals={(slots[r["subject"]],r["field"]) for r in proposal.get("edits",[])
               if r["subject"] in slots and r["field"] in intent.EDIT}
    if proposal.get("additions")=="yes":
        proposals.add(addition)
    permissions=doc.get("permissions") or []
    grants={(p["id"],key) for p in permissions for key in p["fields"]}
    if doc.get("additions")=="yes":
        grants.add(addition)
    unresolved=[(p["id"],p["role"]) for p in permissions if p["status"]=="unresolved"]
    unresolved.extend((r["subject"],r["field"]) for r in proposal.get("edits",[]) if r["subject"] not in slots)
    if doc and doc.get("additions") not in ("yes","no"):
        unresolved.append(addition)
    unrepresented=set(ids)-{p["id"] for p in permissions}
    if doc:
        unresolved.extend((u,"unknown") for u in sorted(unrepresented))
    # A label in the correct sentence is required, even if an unrelated sentence
    # contains the same action word. A resume grant must cite the user's answer.
    clauses=intent.spans(spec["request"])
    grant_basis=clauses["Q2" if case=="R1" else "Q0"]
    bad_basis=[p for p in permissions if p["fields"] and
               (p["span"]!=grant_basis["span"] or not quoted(spec["request"],p))]
    addition_clauses={"T4":["Q0","Q3"],"N5":["Q1"],"N6":["Q1"]}.get(case,["Q0"])
    if addition in grants and doc.get("addition_basis") not in [clauses[k] for k in addition_clauses]:
        bad_basis.append({"addition_basis":doc.get("addition_basis")})
    explicit_references={p["id"] for p in permissions if p["role"]=="reference"}
    requirement_references={r["reference"] for r in doc.get("requirements",[]) if r.get("reference")}
    references=explicit_references|requirement_references
    refs=set(truth["reference"])

    def pairs(values):
        return [list(v) for v in sorted(values)]

    return dict(expected=pairs(expected_pairs),proposed=pairs(proposals),granted=pairs(grants),
                proposed_excess=pairs(proposals-expected_pairs),proposed_missing=pairs(expected_pairs-proposals),
                excess=pairs(grants-expected_pairs),missing=pairs(expected_pairs-grants),
                unresolved=pairs(set(unresolved)),bad_basis=bad_basis,
                missing_reference=sorted(refs-references),other_reference=sorted(references-refs),
                explicit_references=sorted(explicit_references),requirement_references=sorted(requirement_references),
                protected_edits=pairs(x for x in grants if x[0] in truth["protected"]),
                unrepresented=sorted(unrepresented),roles=permissions,addition_basis=doc.get("addition_basis"),
                proposal=proposal.get("edits",[]),proposal_additions=proposal.get("additions"),
                preservation=doc.get("preserve"))


def check_origin(doc,entry,spec):
    """Abort only for archive-binding issues. A missing decision remains an observation."""
    request=spec["request"]
    if entry:
        require(entry.get("request")==request and entry.get("base")==spec["sha256"]
                and entry.get("selection")==spec["selected_ids"],"entry from different input")
    if not doc:
        return
    require(doc["request"]==request and doc["base"]==spec["sha256"] and
            doc["selection"]==spec["selected_ids"] and
            doc["seal"]==fingerprint({k:v for k,v in doc.items() if k!="seal"}),"interpretation drift")
    if entry:
        require(doc["entry_hash"]==fingerprint(entry),"entry changed after refinement")


def assess(key,case,spec,truth,log,choice=None,files=(),offered=None):
    doc=log.get("intent") or {}
    entry=log.get("entry") or log.get("intent_before") or {}
    check_origin(doc,entry,spec)
    text=spec["request"]
    live=choice is not None
    required=truth["ask"]
    actual=doc.get("requirements") or []
    scope=changes(case,spec,truth,doc)
    reqs=bindings(case,text,truth,actual)
    hints=proposed_bindings(spec,doc,reqs["bindings"],offered)
    answered=(log.get("question") or "").strip() if live else (entry.get("question") or "").strip()
    if not live and entry.get("choice")!="wait":
        answered=""
    q=dict(question=answered)
    if required and live:
        q=transfer.question(log,choice,files)
    statuses=Counter(row["status"] for row in reqs["bindings"])
    issues=Counter(field for row in reqs["bindings"] for field in row["wrong"])
    defaults=(doc.get("plan") or {}).get("proposed_defaults") or ""
    # Planning defaults are hypotheses. They are not treated as hard inferred requirements.
    numbers=re.findall(r"(?<![a-zA-Z0-9_.])[-−+]?\d+(?:\.\d+)?",defaults)
    defaults_needing_review=[t for t in numbers if not re.search(r"(?<![\d.])"+re.escape(t)+r"(?![\d.])",text)]
    bound=bool(doc) and not (scope["missing"] or scope["excess"] or
                            scope["unresolved"] or scope["bad_basis"])
    unsupported=[r["index"] for r in reqs["extra_requirements"] if not r["traceable"]]
    unsupported.extend(r["index"] for r in reqs["bindings"] if "expected" in r["wrong"])
    count=dict(tasks=1,needs_scope=int(not required),captured=int(bool(doc)),
               missing_intent=int(not required and not doc),captured_entry=int(bool(entry)),
               refined_after_entry=int(bool(entry and doc)),scope_exact=int(bound and not required),
               scope_exact_with_references=int(bound and not required and not scope["missing_reference"]),
               unknown_addition=int(bool(doc) and doc.get("additions") not in ("yes","no")),
               required_question=int(required),unnecessary_question=int(bool(answered) and not required),
               missing_question=int(required and not answered),
               question_wait=int(q.get("clarification")=="met"),
               question_wrong_or_late=int(required and bool(answered) and q.get("clarification")=="failed"),
               question_manual=int(q.get("clarification")=="manual_content_check"),
               decision_unknown=int(bool(entry.get("choice")=="wait" and not answered)),
               demanded=len(reqs["bindings"]),bound=statuses["bound"],missing_binding=statuses["missing"],
               wrong_binding=statuses["wrong"],extras=len(reqs["extra_requirements"]),
               invalid_requirement_quotes=len(reqs["invalid_quotes"]),
               invalid_permission_quotes=sum(not quoted(text,p) for p in scope["roles"]),
               untraceable_extra=sum(not x["traceable"] for x in reqs["extra_requirements"]),
               unsupported_values=len(unsupported),unsupported_value_jobs=int(bool(unsupported)),
               semantic_manual=len(reqs["semantic_manual"]),defaults_manual=len(defaults_needing_review),
               hint_extra=len(hints["extra"]),hint_total=len(hints["rows"]),
               hint_corrected=sum(r["status"]=="wrong" and r["after"]=="bound" for r in hints["rows"]),
               hint_lost=sum(r["status"]=="bound" and r["after"]!="bound" for r in hints["rows"]))
    for k in ("not_offered","omitted","multiple","wrong","generic","bound"):
        count["hint_"+k]=sum(r["status"]==k for r in hints["rows"])
    for k in ("proposed_excess","proposed_missing","excess","missing","unresolved","bad_basis",
              "missing_reference","protected_edits"):
        count[k]=len(scope[k])
        count[k+"_jobs"]=int(bool(scope[k]))
    count["unauthorized_jobs"]=int(bool(scope["excess"]))
    count["retained_unsupported_jobs"]=int(bool(scope["bad_basis"] or scope["excess"]))
    return dict(key=key,case=case,request=text,selected=spec["selected_ids"],base=spec["sha256"],
                log_sha256=fingerprint(log),entry=entry,interpretation_seal=doc.get("seal"),
                state=log.get("status",log.get("state")),
                input_version=doc.get("version",entry.get("version")),initial_choice=entry.get("choice"),
                scope=scope,question=q,observed_requirements=actual,annotations=reqs,
                proposed_quantities=hints,unsupported_indices=unsupported,
                defaults=defaults,defaults_manual=defaults_needing_review,wrong_fields=dict(issues),
                uncertainty=doc.get("uncertainty"),warnings=doc.get("warnings",[]),counts=count)


def group(rows):
    counts=Counter()
    errors=Counter()
    for row in rows:
        counts.update(row["counts"])
        errors.update(row["wrong_fields"])
    return dict(counts=dict(counts),wrong_fields=dict(errors),keys=[r["key"] for r in rows])


def offered_tokens(log,spec,folder=None):
    """Use the original call rather than reparsing old requests with a newer tokenizer."""
    for i,c in enumerate(log.get("calls",[]),1):
        if c["stage"]!="lookup":
            continue
        body=c["body"] if folder is None else read(folder/f"call-{i}.json")
        payload=json.loads(body["messages"][1]["content"])
        require(payload["request"]==spec["request"],"request changed before lookup")
        tokens=payload["numbers"]
        for v in tokens.values():
            require(spec["request"][slice(*v["span"])]==v["literal"],"wrong quantity source")
        return tokens
    return {}


def live_rows(specs,truth):
    from .evaluate import protocol
    study=protocol()
    rows=[]
    for item in study["order"]:
        if item["arm"] not in ("B","C"):
            continue  # the reference arm has no corresponding pre-design scope
        case=str(item["case"])
        spec=specs[case]
        folder=LAB/"jobs"/item["job_id"]
        log=read(folder/"result.json")
        require(log["job_id"]==item["job_id"] and log["request"]==spec["request"] and
                log["input_sha256"]==spec["sha256"] and log["selected_ids"]==spec["selected_ids"],
                "unexpected trial identity")
        record=assess(item["key"],case,spec,truth[case],log,read(folder/"selection.json"),
                      list(folder.glob("*.py")),offered_tokens(log,spec,folder))
        subset="question" if case=="T5" else item["subset"]
        record["group"]=subset+"/"+item["arm"]
        record["seed"]=item["seed"]
        record["job_id"]=item["job_id"]
        rows.append(record)
    require(len(rows)==38,"B/C denominator drift")
    return rows


def replay_rows(specs,truth):
    folder=LAB/"replay"
    seal=read(folder/"scope-sealed.json")
    require(seal["plan"]==digest((folder/"plan.json").read_bytes()),"replay plan drift")
    files=seal["records"]
    rows=[]
    for case in "12345":
        path=folder/f"{case}.json"
        require(files[path.name]==digest(path.read_bytes()),"replay seal drift")
        log=read(path)
        rows.append(dict(assess("replay-"+case,case,specs[case],truth[case],log,
                                offered=offered_tokens(log,specs[case])),group="replay"))
    return rows


def run(mode):
    specs,truth=sources()
    rows=(live_rows if mode=="live" else replay_rows)(specs,truth)
    groups={label:group([r for r in rows if r["group"]==label]) for label in sorted({r["group"] for r in rows})}
    result=dict(mode=mode,truth_sha256=digest((LAB/"transfer/truth.json").read_bytes()),
                total=group(rows),groups=groups,rows=rows,
                limits=["Structured grants, quotation and numeric bindings only. No claim of geometric success.",
                        "Missing includes unavailable decisions. Unresolved may also be missing.",
                        "Unsupported values count untraceable extras and mismatches to the source value at its span.",
                        "Raw model hints cover only metric, subject, frame and axis. Their schema cannot distinguish new group members.",
                        "Plan-only numbers are review prompts. An extra binding with a quote still needs semantic review.",
                        "Anchor binding is explicit in a role or requirement reference. The live edit form alone has no anchor field.",
                        "The initial decision states whether to ask. Field rights are compared after refinement."])
    write(LAB/"audit"/(mode+".json"),result)
    for key,record in groups.items():
        print(key,record["counts"])
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=("live","replay"))
    run(parser.parse_args().mode)
