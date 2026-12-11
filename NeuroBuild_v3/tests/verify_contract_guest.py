"""Explicit real-VM checks of the independent comparator, never invoked by unit discovery.

Use --incident only on the separately authorized read-only incident backup.
This script never runs archived model programs or queries the operating DB.
"""
import argparse
import json
from pathlib import Path
import sqlite3
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend import autonomous_agent, contract_validation as cv, placement_guard, sandbox_runner, web_contract
from backend.code_agent import save, utc


WORK = ROOT / "runtime/web-reassessment"
BASE = WORK / "baseline-31c10e3"
DEMO = "209bd0c79ed2e4aec3fb740360a2efe48712e7d2400b4e52b40c9f18e3b6d227"
ARCHIVE = {
    "c324ee5f-fe8d-4f91-bfa4-5ab2a1c84748": "02a8272a5a373c2a2485d69ba1dc7858765351cbab001e7620b7681fb656dd04",
    "9cb5e524-c0c7-46a2-8287-bd34b24f40a9": "12518960836a79ceb3c8fb295fa30b9e4d8d81aa11e86a0b1c184a37fcb9fd3f",
}

# Human-authored comparator controls only, unrelated to the incident project.
PROGRAM = """
import ifcopenshell
import ifcopenshell.api.root as root
import ifcopenshell.api.spatial as spatial
import ifcopenshell.api.geometry as geom
import ifcopenshell.util.representation as reps
import ifcopenshell.util.placement as placement
import ifcopenshell.util.unit as units
import numpy as np

model = ifcopenshell.open('/job/input.ifc')
floor = model.by_type('IfcBuildingStorey')[0]
ctx = reps.get_context(model, 'Model', 'Body', 'MODEL_VIEW')
scale = units.calculate_unit_scale(model)

def solid(kind, name, point, size, outline=None, round_shape=False):
    obj = root.create_entity(model, ifc_class=kind, name=name)
    spatial.assign_container(model, products=[obj], relating_structure=floor)
    xyz = np.eye(4)
    xyz[:3,3] = point
    geom.edit_object_placement(model, product=obj, matrix=xyz, is_si=True)
    if outline:
        rep = geom.add_slab_representation(model, context=ctx, depth=size[2], polyline=outline)
    elif round_shape:
        profile = model.create_entity('IfcCircleProfileDef', ProfileType='AREA', Radius=size[0]/(2*scale))
        rep = geom.add_profile_representation(model, context=ctx, profile=profile, depth=size[2])
    else:
        rep = geom.add_wall_representation(model, context=ctx, length=size[0], thickness=size[1], height=size[2])
    geom.assign_representation(model, product=obj, representation=rep)

def make(mode):
    if mode in ('base','uneven','partial'):
        solid('IfcFooting','F',(-5.,2.,0.),(2.,1.,0.4))
        solid('IfcBeam','A',(-5.,2.,0.4),(2.,0.15,1.))
        solid('IfcBeam','B',(-5.,2.85 if mode != 'partial' else 2.75,0.4),
              (2.,0.15,1.1 if mode == 'uneven' else 1.))
    elif mode == 'move':
        item = model.by_type('IfcFurniture')[0]
        xyz = placement.get_local_placement(item.ObjectPlacement)
        xyz[:3,3] *= scale
        xyz[:2,:2] = [[0,-1],[1,0]]
        xyz[0,3] -= 1.
        geom.edit_object_placement(model, product=item, matrix=xyz, is_si=True)
    elif mode == 'shapes':
        solid('IfcPlate','Round',(-1.5,3.5,0.),(0.9,0.9,0.1),round_shape=True)
        solid('IfcPlate','Corner',(-2.,2.,0.),(1.,1.,0.25),
              [(0.,0.),(1.,0.),(1.,0.5),(0.5,0.5),(0.5,1.),(0.,1.),(0.,0.)])
        solid('IfcPlate','Tri',(-2.,0.,0.),(1.,1.,0.25),[(0.,0.),(1.,0.),(0.,1.),(0.,0.)])
    else:
        h = 1.402 if mode == 'gap' else 1.4
        solid('IfcPlate','Plate',(-5.,2.,h),(2.,1.,0.125))
        if mode == 'tamper':
            model.by_type('IfcFurniture')[0].Name = 'Unexpected'
    model.write('/work/candidate.ifc')
"""


def incident_bytes():
    uri = (BASE / "studio.sqlite3").as_uri() + "?mode=ro&immutable=1"
    with sqlite3.connect(uri, uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        (data,) = db.execute("SELECT ifc FROM project_revisions WHERE project_id='demo' AND revision=1").fetchone()
    if cv.sha(data) != DEMO:
        raise ValueError("Unbound original")
    return data


def main(incident):
    ready = autonomous_agent.check_isolation()
    report = dict(preflight=ready, started_at=utc(), jobs={}, checks={}, model_calls=0, complete=False,
                  comparator_sha256=cv.checker_digest(), control_sha256=cv.sha(Path(__file__).read_bytes()))
    work = WORK / ("constraints-" + uuid4().hex)
    work.mkdir(parents=True)
    print(work, flush=True)

    def produce(label, data=None, script=None):
        source = script or (PROGRAM + f"\nmake({label!r})\n")
        job = sandbox_runner.run_code(source, data)
        report["jobs"][label] = {"job_id": job["job_id"], "source_sha256": cv.sha(source.encode())}
        if job["status"] != "succeeded" or job["warnings"]:
            raise RuntimeError(f"Control {label} failed")
        return sandbox_runner.read_artifact(job["job_id"], "candidate.ifc"), job

    def test(label, source, candidate, expected, products=None, rule=None, ids=None, must_fail=None):
        contract = {"rule": rule or {"action": "add", "products": products}}
        case = dict(contract=contract, contract_sha256=web_contract.digest(contract), selected_ids=ids or [],
                    input_ifc=source, input_sha256=cv.sha(source), checker_sha256=report["comparator_sha256"])
        result = placement_guard.validate(case, candidate)
        ok = (not result.get("evaluation_error") and bool(result.get("checker_job_id"))
              and result["passed"] is (expected is True) and bool(result["unverified"]) == (expected is None)
              and not result["checks"].get("measurable_requirements") is False
              and all(result["checks"].get(k) is False for k in (must_fail or ())))
        report["checks"][label] = dict(matched=ok, expected=expected, **result)
        print(label, ok, result.get("evaluation_error"), [k for k,v in result["checks"].items() if not v], flush=True)

    try:
        if incident:
            data = incident_bytes()
            spec = dict(ifc_class="IfcRoof", shape="box", min=[-6,-4,2.8], size=[12,8,0.2],
                        footprint="IfcSlab", above="IfcWall")
            for job, digest in ARCHIVE.items():
                candidate = (BASE / job / "candidate.ifc").read_bytes()
                if cv.sha(candidate) != digest:
                    raise ValueError("Incident artifact hash mismatch")
                test("archived_" + job, data, candidate, False, [spec],
                     must_fail=["product_0_class", "product_0_min", "product_0_above"])
        source = (cv.semantic.PROBES / "site.py").read_text(encoding="utf8") + "\nbuild('T68',True,False,True,False)\n"
        basic, job = produce("starting", script=source)
        selected = [json.loads(job["stdout"])["Cabinet"]]
        base, _ = produce("base", basic)
        candidate, _ = produce("plate", base)
        plate = dict(ifc_class="IfcPlate", name="Plate", shape="box", min=[-5,2,1.4], size=[2,1,0.125],
                     footprint="IfcFooting", above="IfcBeam")
        test("matched", base, candidate, True, [plate], ids=selected)
        test("wrong_name", base, candidate, False, [dict(plate, name="Different")], must_fail=["product_0_name"])
        test("outside", base, candidate, False, [dict(plate, inside="IfcSlab")], must_fail=["product_0_inside"])
        test("inside", base, candidate, True, [dict(plate, inside="IfcFooting")])
        test("ambiguous", base, candidate, None, [dict(plate, footprint="IfcBeam")])
        test("unchanged", base, base, False, [plate], must_fail=["exact_new_element_count"])
        test("gap", base, produce("gap",base)[0], False, [plate], must_fail=["product_0_above"])
        test("unrelated_change", base, produce("tamper",base)[0], False, [plate],
             must_fail=["all_prior_rooted_objects_preserved"])
        for mode in ("partial", "uneven"):
            baseline = produce(mode,basic)[0]
            test(mode, baseline, produce(mode+"_plate",baseline)[0], None if mode=="uneven" else False, [plate],
                 must_fail=["product_0_support_bounds"] if mode=="partial" else None)
        outlines = [
            dict(ifc_class="IfcPlate",shape="triangle",profile=[[0,0],[1,0],[0,1]],size=[1,1,0.25],min=[-2,0,0]),
            dict(ifc_class="IfcPlate",shape="circle",size=[0.9,0.9,0.1],min=[-1.95,3.05,0]),
            dict(ifc_class="IfcPlate",shape="polygon",profile=[[0,0],[1,0],[1,.5],[.5,.5],[.5,1],[0,1]],
                 size=[1,1,.25],min=[-2,2,0])]
        other = produce("shapes",base)[0]
        test("shapes", base, other, True, outlines)
        test("mirror", base, other, False, [dict(outlines[0], profile=[[0,0],[1,0],[1,1]]),*outlines[1:]],
             must_fail=["product_0_prism", "product_0_centroid"])
        move = dict(action="transform", ifc_class="IfcFurniture", delta=[-1,0,0], rotation_deg=90)
        changed = produce("move",base)[0]
        test("transformed", base, changed, True, rule=move, ids=selected)
        test("wrong_axis", base, changed, False, rule=dict(move, rotation_deg=-90), ids=selected,
             must_fail=["selected_0_world_orientation"])
        report["complete"] = True
    finally:
        report["finished_at"] = utc()
        report["all_passed"] = report["complete"] and all(row["matched"] for row in report["checks"].values())
        save(work / "report.json", report)
    return int(not report["all_passed"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--incident", action="store_true")
    raise SystemExit(main(parser.parse_args().incident))
