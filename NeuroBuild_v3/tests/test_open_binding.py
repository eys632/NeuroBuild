"""Synthetic contract and approval boundaries. No live workspace, VM or model."""
from copy import deepcopy
import json
import sqlite3
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from fastapi import HTTPException

from backend import autonomous_web as web, open_agent, open_delta, open_intent as spec


FIRST, SECOND, LEVEL = "1" * 22, "2" * 22, "3" * 22
BASE, CANDIDATE, TOKEN = "a" * 64, "b" * 64, "c" * 64


def fixture():
    request = "선택한 가구를 X축으로 40cm 이동해줘"
    case = dict(request=request, selected_ids=[FIRST], previous=[], revision="p@1", input_sha256=BASE)
    facts = dict(schema="IFC4", scale=1, types=["IfcFurniture"],
                 levels=[dict(name="L", guid=LEVEL, z=0, elevation=0)],
                 objects=[dict(name="동일 이름", type="IfcFurniture", guid=g, storey=LEVEL,
                               min=[x, 0, 0], max=[x + 1, 1, 1]) for x, g in [(0, FIRST), (4, SECOND)]])
    target = dict(quote="선택한 가구", role="가구", op="edit", count=1, ifc_class="IfcFurniture",
                  existing="E0", reference="", relation="", footprint="independent", physical_form="기존 형상")
    intent = dict(goal=request, requirements=[request], targets=[target], investigate="placement",
                  api="place", action="design")
    plan = dict(assumptions=[], target_0=[dict(delta=[0.4, 0, 0], rotation_deg=0, new_name="")])
    rule = spec.compile_rule(case, facts, intent, plan)
    audit = dict(finding="일치", target_roles=True, physical_form=True, reference_scope=True,
                 explicit_constraints=True, protected_scope=True, covered=[True], action="agree")
    return case, dict(deepcopy(case), version=spec.VERSION, summary=request, intent=intent, rule=rule,
                      assumptions=spec.public_assumptions(rule), proposal=plan, survey=facts, audit=audit)


def accepted_review():
    return dict(finding="일치", role_consistent=True, shape_consistent=True, unchanged_others=True,
                assessments=[dict(observed="확인", status="met")], action="accept")


class IntentBinding(TestCase):
    def test_bound_to_request_revision_selection_previous_and_recompiled_rule(self):
        case, contract = fixture()
        self.assertTrue(spec.binding(contract, case))
        for key, value in dict(request="다른 작업", revision="p@2", input_sha256=CANDIDATE,
                               selected_ids=[SECOND], previous=[SECOND]).items():
            with self.subTest(key=key):
                self.assertFalse(spec.binding(contract, dict(case, **{key: value})))
        for key in ("target_roles", "reference_scope", "physical_form", "explicit_constraints", "protected_scope"):
            audit = dict(contract["audit"], **{key: False})
            self.assertFalse(spec.binding(dict(contract, audit=audit), case))
        self.assertFalse(spec.binding(dict(contract, summary="다른 작업"), case))
        self.assertFalse(spec.binding(dict(contract, assumptions=["무단 변경"]), case))
        contract["rule"]["items"][0]["guid"] = SECOND
        self.assertFalse(spec.binding(contract, case))

    def test_invalid_quote_wrong_target_and_unauthorized_delete(self):
        case, contract = fixture()
        target = contract["intent"]["targets"][0]
        for change in [dict(quote="없는 인용"), dict(existing="E1"), dict(op="delete")]:
            with self.subTest(change=change), self.assertRaises(spec.Unverified):
                spec.identity(case, contract["survey"], dict(contract["intent"], targets=[dict(target, **change)]))
        case.update(request="방금 선택한 가구를 삭제하지 마", previous=[FIRST])
        with self.assertRaises(spec.Unverified):
            spec.identity(case, contract["survey"], dict(contract["intent"], targets=[dict(target, op="delete")]))
        case.update(request="방금 선택한 가구를 이동해줘")
        spec.identity(case, contract["survey"], contract["intent"])
        for previous in ([], [SECOND]):
            with self.assertRaises(spec.Unverified):
                spec.identity(dict(case, previous=previous), contract["survey"], contract["intent"])

    def test_open_form_box_substitution_rejected_despite_positive_review(self):
        request = "곡면 가구를 만들어줘"
        target = dict(op="add", count=1, quote="곡면 가구", ifc_class="IfcFurniture",
                      reference="", footprint="independent")
        item = dict(op="add", shape="open", ifc_class="IfcFurniture", storey=LEVEL,
                    min=[0, 0, 0], size=[1, 1, 1], name="곡면 가구")
        rule = dict(action="changes", items=[item])
        contract = dict(request=request, rule=rule, survey=dict(objects=[], levels=[]),
                        intent=dict(targets=[target], requirements=[request]))
        row = dict(product_index=0, guid=FIRST, ifc_class="IfcFurniture", size_m=item["size"], min_m=item["min"],
                   observed_shape=dict(vertical_simple_prism=True, box_volume_ratio=1.0))
        verdict = dict(checks=dict.fromkeys(open_delta.required_checks(rule), True),
                       measurements=dict(new_objects=[row], changes=[]), unverified=["상세 형상"],
                       candidate_sha256=CANDIDATE, contract_sha256=spec.digest(contract))
        result = open_agent.requirements_review(contract, verdict, accepted_review())
        self.assertEqual(result["action"], "mismatch")
        self.assertIn("직육면체", result["requirements"][0]["evidence"]["limit"])
        row["observed_shape"] = dict(vertical_simple_prism=False, box_volume_ratio=0.6)
        self.assertEqual(open_agent.requirements_review(contract, verdict, accepted_review())["action"], "draft")
        verdict.update(unverified=[], measurements=dict(new_objects=[], changes=[]))
        self.assertEqual(open_agent.requirements_review(contract, verdict, accepted_review())["action"], "draft")


class CandidateBinding(TestCase):
    def setUp(self):
        self.db = db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        self.enterContext(patch.object(web, "enabled", return_value=True))
        self.enterContext(patch.object(web, "connect", return_value=db))
        db.executescript("""
            CREATE TABLE jobs(id TEXT, project_id TEXT, base_revision INTEGER, prompt TEXT, selected_object_id TEXT);
            CREATE TABLE projects(id TEXT, revision INTEGER);
            CREATE TABLE agent_events(id INTEGER PRIMARY KEY, job_id TEXT, kind TEXT, payload TEXT);
            INSERT INTO projects VALUES('p', 1);
        """)
        with patch.object(web, "check_runtime"):
            web.initialize(db)
        case, contract = fixture()
        db.execute("INSERT INTO jobs VALUES('j','p',1,?,?)", (case["request"], FIRST))
        db.execute("INSERT INTO ifc_jobs VALUES('j',?,?,NULL,?)", (web.owner_hash(TOKEN), BASE, "d" * 64))
        self.http = SimpleNamespace(cookies={web.COOKIE: TOKEN})
        sha = spec.digest(contract)
        self.decision = web.Decision(project_id="p", base_revision=1, sha256=CANDIDATE, contract_sha256=sha)
        versions = dict(stage="draft", producer="generator", contract=sha, requirements="e" * 64,
                        placement="f" * 64, agent=open_agent.VERSION)
        row = dict(guid=FIRST, product_index=0, ifc_class="IfcFurniture", translation_m=[0.4, 0, 0],
                   rotation_delta_z_deg=0, original_name="동일 이름", name="동일 이름", op="edit")
        verdict = dict(checker_job_id="checker", input_sha256=BASE, candidate_sha256=CANDIDATE,
                       placement_sha256=versions["placement"], checker_sha256=versions["requirements"],
                       contract_sha256=sha, measurements=dict(new_objects=[], changes=[row]),
                       checks=dict.fromkeys(open_delta.required_checks(contract["rule"]), True),
                       passed=True, unverified=[])
        review = dict(accepted_review(), action="draft")
        assessment = open_agent.requirements_review(contract, verdict, review)
        record = dict(status="draft", contract=contract, validation=verdict, contract_sha256=sha,
                      candidate_sha256=CANDIDATE, review=review, assessment=assessment,
                      unverified=open_agent.public_limit(verdict, assessment))
        binding = dict(candidate_id="c", versions=versions, sha256=CANDIDATE, scene_sha256="1" * 64,
                       runner_id="generator", checker_id="checker", project_id="p", base_revision=1,
                       expires_at="2999-01-01")
        for kind, payload in [
            ("contract", dict(contract=contract, contract_sha256=sha)), ("code", {}),
            ("execution", dict(job_id="generator", verification=dict(status="passed"))),
            ("validation", verdict), ("review", review), ("assessment", assessment),
            ("verdict", record), ("completed", binding),
        ]:
            db.execute("INSERT INTO agent_events(job_id,kind,payload) VALUES('j',?,?)", (kind, json.dumps(payload)))
        db.execute("""INSERT INTO ifc_candidates VALUES('c','j','pending','2026-01-01',?,?,
                      ?,'generator','checker',?,?,?,NULL)""",
                   (binding["expires_at"], CANDIDATE, binding["scene_sha256"], json.dumps(verdict["checks"]),
                    json.dumps(verdict["measurements"]), json.dumps(versions)))
        db.commit()

    def test_previous_only_returns_exact_approved_head_non_deleted_ids(self):
        changes = dict(new_objects=[dict(guid=SECOND)], changes=[dict(guid=FIRST, op="edit"),
                       dict(guid="0" * 22, op="delete"), dict(guid=None)])
        self.db.execute("UPDATE ifc_candidates SET approved_revision=2,changes=?", (json.dumps(changes),))
        self.assertEqual(web.previous_change(self.db, "p", 2, CANDIDATE), [])
        self.db.execute("UPDATE ifc_candidates SET status='approved'")
        self.assertEqual(web.previous_change(self.db, "p", 2, CANDIDATE), [SECOND, FIRST])
        for args in [("q", 2, CANDIDATE), ("p", 1, CANDIDATE), ("p", 2, BASE)]:
            self.assertEqual(web.previous_change(self.db, *args), [])

    def test_draft_preview_only_and_expiry_precedence(self):
        with patch.object(open_delta, "evidence_valid", return_value=True) as checked:
            row = dict(web._candidate(self.db, "c", TOKEN))
            checked.assert_called_once()
            self.assertEqual(web.candidate_state(row), "draft")
            self.assertEqual(web.candidate_state(dict(row, head=2)), "stale")
            self.assertEqual(web.candidate_state(dict(row, expires_at="2000")), "expired")
            with patch.object(web, "_bound", side_effect=AssertionError("read before guard")):
                for handler, args in [(web.approve, (self.decision,)), (web.download, ())]:
                    with self.subTest(handler=handler.__name__), self.assertRaises(HTTPException) as err:
                        handler("c", *args, self.http)
                    self.assertEqual(err.exception.status_code, 409)
                    self.assertIn("초안", err.exception.detail)
        self.assertEqual(self.db.execute("SELECT revision FROM projects").fetchone()[0], 1)

    def test_foreign_session_and_draft_flag_escalation_denied(self):
        with self.assertRaises(HTTPException) as err:
            web._candidate(self.db, "c", "0" * 64)
        self.assertEqual(err.exception.status_code, 403)
        self.db.execute("UPDATE ifc_candidates SET versions='{}'")
        with self.assertRaises(HTTPException) as err:
            web._candidate(self.db, "c", TOKEN, self.decision, approving=True)
        self.assertEqual(err.exception.status_code, 409)

    def test_tampered_saved_check_measurement_event_and_plan_rejected(self):
        for sql in ["UPDATE ifc_candidates SET checks='{}'", "UPDATE ifc_candidates SET changes='{}'",
                    "UPDATE agent_events SET payload='{}' WHERE kind='review'",
                    "UPDATE agent_events SET id=99 WHERE kind='contract'",
                    "UPDATE jobs SET prompt='변경'", "UPDATE jobs SET selected_object_id=NULL"]:
            with self.subTest(sql=sql), patch.object(open_delta, "evidence_valid", return_value=True):
                self.db.execute(sql)
                with self.assertRaises(HTTPException) as err:
                    web._candidate(self.db, "c", TOKEN)
                self.assertEqual(err.exception.status_code, 409)
                self.db.rollback()
