"""Clause-to-measurement controls only. No model, VM, IFC or application data."""
from copy import deepcopy
from unittest import TestCase

from backend import open_delta, open_evidence as evidence


REF, OBJECT, LAYER = ("R" * 22, "T" * 22, "L" * 22)
SUPPORT = dict(guid=REF, type="IfcPlate", name="Alpha", min=[0, 0, 0], max=[4, 4, 1])
EXISTING = dict(guid=OBJECT, type="IfcMember", name="Beta", min=[5, 5, 0], max=[6, 6, 1])


def addition(quote="물체", n=1, size=(0.4, 0.3, 0.8), shape="box", support=False):
    t = dict(quote=quote, op="add", count=n, ifc_class="IfcMember",
             reference="E0" if support else "", footprint="part" if support else "independent")
    item = dict(op="add", name="Sample", ifc_class=t["ifc_class"], size=list(size), shape=shape, storey=LAYER)
    records = []
    for i in range(n):
        row = dict(ifc_class=item["ifc_class"], name=item["name"], storey=LAYER, size_m=list(size),
                   min_m=[i * (size[0] + 0.2), 0, 1], volume_m3=size[0] * size[1] * size[2],
                   observed_shape=dict(xy_outer_vertices=4, box_volume_ratio=1.0))
        if support:
            item["support"] = REF
            row.update(support=REF, xy_contact_m2=size[0] * size[1], gap_m=0, support_top_m2=16)
        records.append((dict(item, min=row["min_m"]), row))
    return t, records


def change(quote="Beta", delta=(0, 0, 0), angle=0, new_name=None, remove=False):
    t = dict(quote=quote, op="delete" if remove else "edit", count=1,
             ifc_class=EXISTING["type"], existing="E1", reference="")
    item = dict(op=t["op"], guid=OBJECT, ifc_class=t["ifc_class"])
    row = dict(item, name=new_name or EXISTING["name"], original_name=EXISTING["name"])
    if not remove:
        item.update(delta=list(delta), rotation_deg=angle)
        if new_name:
            item["name"] = new_name
        row.update(translation_m=list(delta), rotation_delta_z_deg=angle)
    return t, [(item, row)]


def case(request, *parts, extra=(), previous=(), selected=()):
    items, added, changed = [], [], []
    for target, pairs in parts:
        for spec, row in pairs:
            i = len(items)
            items.append(spec)
            if target["op"] == "add":
                added.append(dict(row, product_index=i, guid=str(i).zfill(22)))
            else:
                changed.append(dict(row, product_index=i))
    rule = dict(action="changes", items=items)
    contract = dict(request=request, rule=rule, previous=list(previous), selected_ids=list(selected),
                    intent=dict(targets=[t for t, _ in parts], requirements=list(extra)),
                    survey=dict(objects=[SUPPORT, EXISTING], levels=[]))
    data = dict(new_objects=added[::-1], changes=changed, protected_sha256="f" * 64)
    verdict = dict(checks=dict.fromkeys(open_delta.required_checks(rule), True), measurements=data)
    return contract, verdict


class EvidenceTests(TestCase):
    def status(self, request, *parts, **kwargs):
        return [row["status"] for row in evidence.assess(*case(request, *parts, **kwargs))]

    def test_prior_change_and_current_verbs_have_distinct_scopes(self):
        for term in ("이동한","회전한","추가한"):
            self.assertEqual(self.status("방금 "+term+" 객체를 삭제해줘",change("객체",remove=True),
                                         previous=[OBJECT]),["supported"])
        for phrase in ("방금 이동한 객체를 회전하고 삭제해줘", "방금 추가한 객체를 이동하고 삭제해줘",
                       "직전에 회전한 객체를 삭제하고 물체를 추가해줘"):
            self.assertNotEqual(self.status(phrase,change("객체",remove=True),previous=[OBJECT]),["supported"])
        self.assertEqual(self.status("방금 이동한 객체를 삭제하지 마",change("객체",remove=True),
                                     previous=[OBJECT]),["mismatch"])

    def test_provenance_scope_order_and_purity(self):
        args = case("가로 40cm 물체 하나를 추가해. Beta를 위로 150mm 이동해.",
                    addition(), change(delta=[0, 0, 0.15]), extra=["기존의 나머지 객체 보존"])
        saved = deepcopy(args)
        first, second, last = evidence.assess(*args)
        self.assertEqual(args, saved)
        self.assertEqual(first["status"], "supported")
        self.assertEqual(second["status"], "supported")
        self.assertIn("item_0_size", first["checks"])
        self.assertNotIn("item_1_translation", first["checks"])
        self.assertIn("item_1_translation", second["checks"])
        self.assertEqual(second["guids"], [OBJECT])
        self.assertEqual(second["values"]["objects"][0]["translation_m"], [0, 0, 0.15])
        self.assertIn("protected_graph", last["checks"])
        self.assertEqual(last["values"]["protected_sha256"], "f" * 64)
        second["values"]["objects"][0]["translation_m"][2] = 0
        self.assertEqual(args, saved)

    def test_assignment_by_quote_not_a_pool_of_unordered_numbers(self):
        request = "갑을 가로 60cm로 생성하고 을을 가로 40cm로 생성해"
        short = (0.4, 0.2, 0.3)
        tall = (0.6, 0.2, 0.3)
        self.assertEqual(self.status(request, addition("갑", size=short), addition("을을", size=tall)), ["mismatch"])
        self.assertEqual(self.status(request, addition("갑", size=tall), addition("을을", size=short)), ["supported"])

    def test_gap_is_not_any_matching_length(self):
        prompt = "물체 세 개를 간격 20cm로 추가해"
        c, v = case(prompt, addition(n=3))
        group, = evidence.assess(c, v)
        self.assertEqual(group["values"]["adjacent_gaps_m"], [0.2, 0.2])
        self.assertEqual(group["status"], "supported")
        v["measurements"]["new_objects"][0]["min_m"][0] += 0.03
        self.assertEqual(evidence.assess(c, v)[0]["status"], "mismatch")
        self.assertEqual(self.status(prompt, addition(n=2)), ["mismatch"])
        self.assertEqual(self.status("물체 2개를 간격 40cm로 배치해", addition(n=2)), ["mismatch"])

    def test_explicit_form_and_missing_evidence(self):
        self.assertEqual(self.status("삼각형 물체를 생성해", addition()), ["mismatch"])
        self.assertEqual(self.status("물체를 만들어", addition(shape="open")), ["unverified"])
        self.assertEqual(self.status("물체를 만들어. 색상도 바꿔", addition()), ["supported", "unverified"])
        self.assertEqual(self.status("물체를 만들어. 다른 제품을 추가해", addition()), ["supported", "unverified"])
        self.assertEqual(self.status("높이 40cm 물체 한 개 추가", addition()), ["mismatch"])
        self.assertEqual(self.status("40×30×80cm 물체 한 개 추가", addition()), ["supported"])
        self.assertEqual(self.status("30×40×80cm 물체 한 개 추가", addition()), ["mismatch"])
        self.assertEqual(self.status("IfcPlate를 만들어", addition("IfcPlate")), ["mismatch"])

    def test_actual_contact_and_identifier(self):
        request = "선택한 기준 위에 물체를 추가해"
        c, v = case(request, addition(support=True), selected=[REF])
        row, = evidence.assess(c, v)
        self.assertEqual(row["status"], "supported")
        self.assertIn(REF, row["guids"])
        self.assertIn("item_0_support", row["checks"])
        v["measurements"]["new_objects"][0]["xy_contact_m2"] = 16
        self.assertEqual(evidence.assess(c, v)[0]["status"], "mismatch")
        self.assertEqual(self.status(request, addition(support=True), selected=[OBJECT]), ["mismatch"])
        self.assertEqual(self.status("기준 위에 물체를 추가해", addition()), ["unverified"])

    def test_edit_permissions_and_actual_motion(self):
        self.assertEqual(self.status("방금 추가한 것을 위로 1m 이동해", change("것", [0, 0, 1]),
                                     previous=[OBJECT]), ["supported"])
        self.assertEqual(self.status("방금 추가한 것을 위로 1m 이동해", change("것", [0, 0, 1]),
                                     previous=[REF]), ["mismatch"])
        self.assertEqual(self.status("Beta를 위로 10cm 올려", change(delta=[0, 0, -0.1])), ["mismatch"])
        self.assertEqual(self.status("Beta를 -X축으로 0.3m 이동해", change(delta=[-0.3, 0, 0])), ["supported"])
        self.assertEqual(self.status("Beta를 X축으로 1m 이동해", change(delta=[1, 0, 1])), ["mismatch"])
        self.assertEqual(self.status("Beta를 시계방향 30도 회전해", change(angle=30)), ["mismatch"])
        self.assertEqual(self.status("Beta를 반시계 방향 30도 회전해", change(angle=30)), ["supported"])
        self.assertEqual(self.status("Beta 이름을 Gamma로 변경해", change(new_name="Gamma")), ["supported"])
        self.assertEqual(self.status("Beta 이름을 Gamma로 변경해", change(new_name="Alpha")), ["mismatch"])
        self.assertEqual(self.status("물체 높이 1m 추가하고 Beta 이름을 Gamma로 변경해",
                                     addition(size=[1, 1, 1]), change(new_name="Gamma", delta=[0, 0, 1])), ["mismatch"])

    def test_destructive_scope_and_negation(self):
        self.assertEqual(self.status("Beta는 남기고 Alpha를 삭제해", change(remove=True)), ["mismatch"])
        self.assertEqual(self.status("Alpha를 삭제해", change("Alpha", remove=True)), ["mismatch"])
        self.assertEqual(self.status("Beta를 없애지 마", change(remove=True)), ["mismatch"])
        self.assertEqual(self.status("Beta를 삭제해", change(remove=True)), ["supported"])
        self.assertEqual(self.status("물체를 추가하지 마", addition()), ["mismatch"])

    def test_missing_false_duplicate_or_tampered_evidence(self):
        c, v = case("물체를 추가해", addition())
        del v["checks"]["item_0_class"]
        self.assertEqual(evidence.assess(c, v)[0]["status"], "unverified")
        v["checks"]["item_0_class"] = False
        self.assertEqual(evidence.assess(c, v)[0]["status"], "mismatch")
        v["measurements"]["new_objects"] *= 2
        self.assertEqual(evidence.assess(c, v)[0]["status"], "unverified")
        c, v = case("물체를 추가해", addition())
        v["measurements"]["new_objects"][0]["ifc_class"] = "IfcPlate"
        self.assertEqual(evidence.assess(c, v)[0]["status"], "mismatch")

    def test_no_credit_for_omission_or_wrong_frame(self):
        self.assertEqual(self.status("물체를 추가하고 다른 장치를 추가해", addition()), ["unverified"])
        self.assertEqual(self.status("물체를 최소 Z=0.8m에 추가해", addition()), ["mismatch"])
        self.assertEqual(self.status("물체를 Z=0.8m에 추가해", addition()), ["unverified"])
        self.assertEqual(self.status("물체를 최소 Z=1m에 추가해", addition()), ["supported"])
        self.assertEqual(self.status("Beta를 위로 1m 이동하고 이름을 Gamma로 변경해",
                                     change(delta=[0, 0, 1])), ["mismatch"])
        c, v = case("Alpha 위에 물체를 추가해", addition(support=True))
        c["intent"]["targets"][0]["footprint"] = "whole"
        c["rule"]["items"][0]["cover"] = REF
        v["measurements"]["new_objects"][0]["cover"] = REF
        v["checks"]["item_0_cover"] = True
        self.assertEqual(evidence.assess(c, v)[0]["status"], "unverified")
        c["request"] = "Alpha 위에 물체를 부분적으로 추가해"
        self.assertEqual(evidence.assess(c, v)[0]["status"], "mismatch")

    def test_language_review_cannot_override_measurements(self):
        from backend.open_agent import requirements_review

        review = dict(finding="모든 조건 만족", role_consistent=True, shape_consistent=True,
                      unchanged_others=True, assessments=[dict(observed="충족", status="met")], action="accept")
        for text, expected in (("높이 40cm 물체를 추가해", "mismatch"), ("특정 재료로 물체를 추가해", "draft"),
                               ("높이 80cm 물체를 추가해", "passed")):
            with self.subTest(text=text):
                c, v = case(text, addition())
                v.update(candidate_sha256="a" * 64, contract_sha256="b" * 64, unverified=[])
                result = requirements_review(c, v, review)
                self.assertEqual(result["action"], expected)
                self.assertIn("item_0_size", result["requirements"][0]["evidence"]["checks"])
