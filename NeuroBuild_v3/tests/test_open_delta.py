"""Boundary tests. Run this file with --guest for separate real Hyper-V controls.

The guest controls use only synthetic data and developer programs. They do not
run application planning, language models, approval, user data or host IFC code.
"""
import ast
from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import open_delta as delta


LEVEL, REF, OBJECT = "0" * 22, "1" * 22, "2" * 22
ADD = dict(op="add", ifc_class="IfcPlate", storey=LEVEL, shape="box", name="Panel",
           size=[0.4, 0.4, 0.18], min=[10, 5, 3], support=REF, cover=REF)
EDIT = dict(op="edit", guid=OBJECT, ifc_class="IfcFurniture", delta=[-1, 0, 0], rotation_deg=90, name="새 이름")
REMOVE = dict(op="delete", guid="3" * 22, ifc_class="IfcWall")


def case_for(source, items, label="control"):
    contract = dict(rule={"action": "changes", "items": items}, selected_ids=[],
                    input_sha256=delta.sha(source), request="synthetic " + label)
    return dict(input_ifc=source, input_sha256=delta.sha(source), selected_ids=[], request=contract["request"],
                contract=contract, contract_sha256=delta._digest(contract))


class ChangeSetBoundaries(TestCase):
    def test_mixed_and_unknown_geometry_predicates(self):
        ast.parse(delta.checker_source())
        self.assertLess(len(delta.checker_source()), delta.sandbox.MAX_CODE)
        rule = dict(action="changes", items=[ADD, EDIT, REMOVE])
        self.assertTrue(delta.valid_rule(rule, []))
        self.assertTrue(delta.valid_rule(rule, [REF]))
        self.assertNotEqual(delta.rule_digest(rule, []), delta.rule_digest(rule, [REF]))
        required = delta.required_checks(rule)
        self.assertTrue({"protected_graph", "item_0_cover", "item_0_support", "item_0_prism", "item_0_volume",
                         "item_1_name", "item_1_translation", "item_1_vertices", "item_1_orientation",
                         "item_2_removed", "free_placement_has_clear_world_bounds"} <= required)
        free = dict(action="changes", items=[dict(ADD, shape="open")])
        self.assertTrue(delta.valid_rule(free, []))
        self.assertNotIn("item_0_prism", delta.required_checks(free))
        self.assertIn("item_0_volume", delta.required_checks(free))

    def test_malformed_and_ambiguous_rules(self):
        examples = [[], [EDIT, EDIT], [ADD] * 17, [dict(ADD, storey="unknown")], [dict(ADD, support=OBJECT), EDIT],
                    [dict(ADD, size=[0, 0.1, 0.1])], [dict(ADD, min=[0, True, 1])], [dict(ADD, shape="triangle")],
                    [dict(ADD, profile=[])], [dict(ADD, shape="open", size=[1, 1, float("nan")])],
                    [dict(ADD, name="")], [dict(ADD, cover=0)], [dict(ADD, op="other")], [dict(ADD, code="x")],
                    [dict(REMOVE, delta=[])], [dict(EDIT, rotation_deg=True)], [dict(EDIT, rotation_deg=361)],
                    [dict(EDIT, name="\n")], [dict(EDIT, guid="missing")], [dict(EDIT, extra=True)]]
        for items in examples:
            with self.subTest(items=items):
                self.assertFalse(delta.valid_rule(dict(action="changes", items=items), []))
        self.assertFalse(delta.valid_rule(dict(action="changes", items=[EDIT]), [OBJECT, OBJECT]))

    @patch.object(delta.sandbox, "run_code")
    def test_substitution_prevents_probe(self, run):
        case = case_for(b"baseline", [ADD])
        for change in [{"input_sha256": "wrong"}, {"input_ifc": b"other"}, {"selected_ids": [REF]},
                       {"request": "other"}, {"contract_sha256": "other"}, {"checker_sha256": "other"}]:
            result = delta.validate({**case, **change}, b"candidate")
            self.assertFalse(result["passed"])
            self.assertIn("evaluation_error", result)
        run.assert_not_called()

    @patch.object(delta.sandbox, "read_artifact", return_value=b"baseline")
    @patch.object(delta.sandbox, "run_code")
    def test_unbound_guest_record_stops_before_candidate(self, run, artifact):
        run.return_value = dict(job_id=str(uuid4()), status="succeeded", verification={"status": "passed"},
                                duration_ms=1, warnings=[], stdout=json.dumps({"ifc_sha256": "different"}))
        result = delta.validate(case_for(b"baseline", [ADD]), b"candidate")
        self.assertFalse(result["passed"])
        self.assertIsNone(result["checker_job_id"])
        self.assertIn("evaluation_error", result)
        run.assert_called_once()


def guest_controls():
    from backend.autonomous_agent import check_isolation
    from backend.code_agent import save, utc
    from verify_contract_guest import PROGRAM

    report = dict(started_at=utc(), preflight=check_isolation(), version=delta.checker_digest(), model_calls=0,
                  jobs={}, entries=[], complete=False)
    folder = Path(__file__).resolve().parents[1] / "runtime/generalization/open-delta" / str(uuid4())
    folder.mkdir(parents=True)
    print(folder, flush=True)

    def produce(label, source, original=None):
        (folder / f"{label}.py").write_text(source, encoding="utf-8", newline="\n")
        job = delta.sandbox.run_code(source, original)
        report["jobs"][label] = dict(job_id=job["job_id"], source_sha256=delta.sha(source.encode()))
        if job["status"] != "succeeded" or job["warnings"]:
            raise RuntimeError(f"Control {label} failed at {job['job_id']}")
        return delta.sandbox.read_artifact(job["job_id"], "candidate.ifc"), json.loads(job["stdout"])

    def compare(label, items, candidate, expected, blocked=None):
        case = case_for(base, items, label)
        result = delta.validate(case, candidate)
        met = (not result.get("evaluation_error") and result["passed"] is (expected is True)
               and bool(result["unverified"]) == (expected is None)
               and (not blocked or result["checks"].get(blocked) is False))
        if expected is not False:
            rule = case["contract"]["rule"]
            met &= delta.evidence_valid(rule, [], result)
            rows = result["measurements"].get("new_objects", [])
            if rows and "observed_shape" in rows[0]:
                changed = deepcopy(result)
                changed["measurements"]["new_objects"][0]["volume_m3"] *= 0.9
                met &= not delta.evidence_valid(rule, [], changed)
                if expected is None:
                    shape = rows[0]["observed_shape"]
                    met &= shape["xy_through_holes"] == 1 and abs(shape["low_cap_m2"] - 0.07) < 1e-7
                    met &= not delta.evidence_valid(rule, [], dict(result, passed=True, unverified=[]))
                elif label == "mixed":
                    met &= rows[0]["observed_shape"]["box_volume_ratio"] == 1
                    met &= result["measurements"]["changes"][0]["rotation_delta_z_deg"] == 90
                elif label == "second_floor":
                    by_name = {r["name"]: r["observed_shape"] for r in rows}
                    met &= by_name["Wedge"]["xy_outer_vertices"] == 3 and by_name["Round"]["xy_outer_vertices"] > 12
            else:
                met = False
        report["entries"].append(dict(label=label, contract=case["contract"], expected=expected, met=met, result=result))
        print(label, met, result.get("evaluation_error"), [k for k, v in result["checks"].items() if not v], flush=True)
        save(folder / "report.json", report)

    try:
        source = delta.PROBE.with_name("site.py").read_text(encoding="utf8") + "\nbuild('T71',True,True,True,False)\n"
        base, ids = produce("two_levels_mm_rotated", source)
        prefix = PROGRAM.split("def make(mode):")[0] + "\nimport json\n"
        tail = """
model.write("/work/candidate.ifc")
print(json.dumps({s.Name:s.GlobalId for s in model.by_type("IfcBuildingStorey")}))
"""
        mixed = """
solid('IfcPlate','Panel',(10.,5.,3.),(.4,.4,.18))
item = model.by_type('IfcFurniture')[0]
xyz = placement.get_local_placement(item.ObjectPlacement)
xyz[:3,3] *= scale
xyz[:2,:2] = [[0,-1],[1,0]]
xyz[0,3] -= 1.
item.Name='새 이름'
geom.edit_object_placement(model,product=item,matrix=xyz,is_si=True)
root.remove_product(model,product=model.by_type("IfcWall")[0])
"""
        data, levels = produce("mixed", prefix + mixed + tail, base)
        addition = dict(ADD, storey=levels["L0"], support=ids["Post"], cover=ids["Post"])
        edit = dict(EDIT, guid=ids["Cabinet"])
        remove = dict(REMOVE, guid=ids["Guard"])
        compare("mixed", [addition, edit, remove], data, True)
        hollow = """
part = root.create_entity(model, ifc_class="IfcPlate", name="Panel")
spatial.assign_container(model, products=[part], relating_structure=floor)
xyz = np.eye(4)
xyz[:3,3] = (10.2, 5.2, 3.)
geom.edit_object_placement(model, product=part, matrix=xyz, is_si=True)
p = model.create_entity("IfcRectangleHollowProfileDef", ProfileType="AREA", XDim=0.4/scale, YDim=0.4/scale,
                        WallThickness=0.05/scale)
rep = geom.add_profile_representation(model, context=ctx, profile=p, depth=0.18)
geom.assign_representation(model, product=part, representation=rep)
"""
        voided, _ = produce("open_hollow", prefix + hollow + tail, base)
        shape = dict(addition, shape="open")
        del shape["cover"]
        compare("unverified_form", [shape], voided, None)
        compare("wrong_storey", [dict(addition, storey=levels["L1"]), edit, remove],
                data, False, "item_0_storey")
        compare("wrong_class", [dict(addition, ifc_class="IfcBeam"), edit, remove],
                data, False, "item_0_class")
        compare("wrong_orientation", [addition, dict(edit, rotation_deg=-90), remove],
                data, False, "item_1_orientation")
        compare("wrong_displacement", [addition, dict(edit, delta=[-0.5, 0, 0]), remove],
                data, False, "item_1_translation")
        compare("wrong_name", [addition, dict(edit, name="different"), remove], data, False, "item_1_name")
        compare("wrong_support", [dict(addition, support=ids["Deck"]), edit, remove],
                data, False, "item_0_support")
        compare("wrong_outline", [dict(addition, cover=ids["Deck"]), edit, remove],
                data, False, "item_0_cover")
        compare("extra_deletion", [addition, edit], data, False, "protected_graph")
        compare("extra_edit", [addition, remove], data, False, "protected_graph")
        compare("extra_creation", [edit, remove], data, False, "exact_new_element_count")
        compare("unchanged", [addition, edit, remove], base, False, "changed_bytes")
        tamper = mixed + "\nmodel.by_type('IfcSlab')[0].Description='Unexpected'\n"
        changed, _ = produce("tamper", prefix + tamper + tail, base)
        compare("unrelated_attribute", [addition, edit, remove], changed, False, "protected_graph")
        conflict, _ = produce("conflict", prefix + "solid('IfcPlate','Panel',(10.,5.,1.),(.4,.4,.18))" + tail, base)
        partial = {k: v for k, v in addition.items() if k not in ("support", "cover")}
        compare("overlap", [dict(partial, min=[10, 5, 1])], conflict, False, "free_placement_has_clear_world_bounds")
        top = """
floor = next(s for s in model.by_type("IfcBuildingStorey") if s.Name=="L1")
solid("IfcPlate","Round",(4.,4.,4.),(.9,.9,.1),round_shape=True)
solid("IfcPlate","Wedge",(0.,1.,4.),(1.,1.,.25),[(0.,0.),(1.,0.),(0.,1.),(0.,0.)])
"""
        other, _ = produce("top", prefix + top + tail, base)
        circle = dict(partial, name="Round", shape="circle", storey=levels["L1"], min=[3.55, 3.55, 4],
                      size=[0.9, 0.9, 0.1])
        triangle = dict(partial, name="Wedge", shape="triangle", storey=levels["L1"], size=[1, 1, 0.25],
                        min=[0, 1, 4], profile=[[0, 0], [1, 0], [0, 1]])
        compare("second_floor", [triangle, circle], other, True)
        compare("mirror", [dict(triangle, profile=[[1, 0], [0, 1], [1, 1]]), circle], other, False, "item_0_prism")
        report["complete"] = True
    finally:
        report["finished_at"] = utc()
        report["all_passed"] = report["complete"] and all(entry["met"] for entry in report["entries"])
        save(folder / "report.json", report)
    return 0 if report["all_passed"] else 1


if __name__ == "__main__" and sys.argv[1:] == ["--guest"]:
    raise SystemExit(guest_controls())
