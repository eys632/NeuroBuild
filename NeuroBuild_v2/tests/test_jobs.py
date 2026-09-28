"""Real DB/IFC tests; model doubles here test orchestration, never model quality."""

from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
from uuid import UUID, uuid4

import psycopg
from psycopg import sql

from ifc_fixtures import build_fixture
import test_persistence as persistence_tests
from neurobuild.application.workflow import RenovationService, WorkflowStatus
from neurobuild.application.workflow_codec import data, workflow_from_data
from neurobuild.domain.contracts import Length, LengthUnit, MoveFurniture, RequirementStatus, SemanticRequirement
from neurobuild.domain.errors import DomainError
from neurobuild.infrastructure.artifacts import LocalArtifactStore
from neurobuild.infrastructure.ifc_engine import IfcEngine
from neurobuild.infrastructure.jobs import JobRepository, WorkflowWorker
from neurobuild.infrastructure.persistence import PostgresStore


@unittest.skipUnless(persistence_tests.TEST_DSN, "Private PostgreSQL required")
class DurableJobTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Reuse the existing private-socket safety gate, not another DB config.
        persistence_tests.PersistenceIntegrationTests.setUpClass.__func__(cls)

    setUp = persistence_tests.PersistenceIntegrationTests.setUp
    new_store = persistence_tests.PersistenceIntegrationTests.new_store
    drop_owned_schema = persistence_tests.PersistenceIntegrationTests.drop_owned_schema
    statement = persistence_tests.PersistenceIntegrationTests.statement

    def setup_project(self):
        self.engine = IfcEngine()
        self.queue = JobRepository(self.store, self.engine)
        self.model = Mock()
        self.project = self.store.create_project("Durable fixture")
        self.fixture = build_fixture(storey_angle_degrees=45)
        self.base = RenovationService(self.store, self.engine).import_ifc(
            self.project.project_id, self.fixture.source(), uuid4())
        self.req = SemanticRequirement(uuid4(), self.project.project_id, self.base.revision_id,
            "창가 파란 책상을 프로젝트 +X축으로 1m 이동", "창가 파란 책상", RequirementStatus.READY,
            MoveFurniture(Length(Decimal("1"), LengthUnit.M), Length(Decimal("0"), LengthUnit.M)))
        self.model.extract.return_value = self.req

    def analyze(self):
        self.setup_project()
        job = self.queue.enqueue(self.project.project_id, "ANALYZE",
            {"source_text": self.req.source_text, "axis_convention": "project_xy"}, uuid4(), base=self.base.revision_id)
        with WorkflowWorker(self.queue, self.model) as worker:
            worker.run_once()
        self.assertEqual(self.queue.job(self.project.project_id, UUID(job["job_id"]))["status"], "succeeded")
        return workflow_from_data(self.queue.reviews(self.project.project_id)[0])

    def create(self):
        workflow = self.analyze()
        response = self.queue.respond(self.project.project_id, workflow.workflow_id, "TARGET",
            {"global_id": self.fixture.target_id, "confirmed": True}, uuid4())
        with WorkflowWorker(self.queue, self.model) as worker:
            worker.run_once()
        return workflow_from_data(self.queue.reviews(self.project.project_id)[0])

    def approve(self):
        workflow = self.create()
        response = self.queue.respond(self.project.project_id, workflow.workflow_id, "PROPOSAL",
            {"proposal_id": str(workflow.proposal.proposal_id), "fingerprint": workflow.proposal.fingerprint,
             "approved": True}, uuid4())
        return workflow, UUID(response["job_id"])

    def test_roundtrip_restart_and_separate_approval(self):
        workflow = self.create()
        self.assertEqual(workflow.status, WorkflowStatus.WAIT_APPROVAL)
        self.assertIsNone(workflow.approval)
        self.assertEqual(self.store.get_project(self.project.project_id).head_revision_id, self.base.revision_id)
        reloaded = JobRepository(self.new_store(), IfcEngine())
        self.assertEqual(workflow_from_data(reloaded.reviews(self.project.project_id)[0]), workflow)
        with WorkflowWorker(reloaded, self.model) as worker:
            self.assertFalse(worker.run_once())

    def test_apply_publishes_revision_review_and_job_together(self):
        workflow, job_id = self.approve()
        with WorkflowWorker(self.queue, self.model) as worker:
            worker.run_once()
        job = self.queue.job(self.project.project_id, job_id)
        self.assertEqual(job["status"], "succeeded")
        self.assertEqual(job["proposal_id"], str(workflow.proposal.proposal_id))
        result = self.store.get_revision(UUID(job["result_revision_id"]))
        self.assertEqual(result.parent_revision_id, self.base.revision_id)
        self.assertEqual(self.store.get_project(self.project.project_id).head_revision_id, result.revision_id)
        review = workflow_from_data(self.queue.reviews(self.project.project_id)[0])
        self.assertEqual(review.status, WorkflowStatus.APPLIED)
        self.assertEqual(review.result_revision_id, result.revision_id)
        self.assertEqual(self.artifacts.read_bytes(self.base.artifact), self.fixture.source())
        self.assertEqual(len(self.store.list_revisions(self.project.project_id)), 2)

    def test_duplicate_approval_returns_same_apply_job(self):
        workflow, job_id = self.approve()
        response = self.queue.respond(self.project.project_id, workflow.workflow_id, "PROPOSAL",
            {"proposal_id": str(workflow.proposal.proposal_id), "fingerprint": workflow.proposal.fingerprint,
             "approved": True}, uuid4())
        self.assertEqual(UUID(response["job_id"]), job_id)
        self.assertEqual(len([job for job in self.queue.jobs() if job["kind"] == "APPLY"]), 1)
        with self.assertRaises(DomainError):
            self.queue.respond(self.project.project_id, workflow.workflow_id, "PROPOSAL",
                {"proposal_id": str(workflow.proposal.proposal_id), "fingerprint": "0"*64, "approved": True}, uuid4())

    def test_single_session_lock_and_interrupted_never_reclaimed(self):
        self.setup_project()
        job = self.queue.enqueue(self.project.project_id, "ANALYZE", {"source_text": "x"}, uuid4(), base=self.base.revision_id)
        with WorkflowWorker(self.queue, self.model) as first:
            with self.assertRaises(DomainError) as caught:
                with WorkflowWorker(self.queue, self.model):
                    pass
            self.assertEqual(caught.exception.code, "WORKER_ALREADY_RUNNING")
            first._claim()
        with WorkflowWorker(self.queue, self.model) as replacement:
            self.assertFalse(replacement.run_once())
        result = self.queue.job(self.project.project_id, UUID(job["job_id"]))
        self.assertEqual(result["status"], "interrupted")
        self.assertTrue(result["recovery_required"])
        self.model.extract.assert_not_called()

    def test_late_apply_result_rolls_back_head_and_review(self):
        workflow, job_id = self.approve()
        original = self.engine.move_furniture
        def expire(*args):
            output = original(*args)
            self.statement("UPDATE jobs SET deadline_at=clock_timestamp()-interval '1 second' WHERE job_id=%s", (job_id,))
            return output
        self.engine.move_furniture = expire
        with WorkflowWorker(self.queue, self.model) as worker:
            worker.run_once()
        self.assertEqual(self.queue.job(self.project.project_id, job_id)["status"], "timed_out")
        self.assertEqual(self.store.get_project(self.project.project_id).head_revision_id, self.base.revision_id)
        self.assertEqual(len(self.store.list_revisions(self.project.project_id)), 1)
        self.assertEqual(workflow_from_data(self.queue.reviews(self.project.project_id)[0]).status, WorkflowStatus.APPROVED)

    def test_connection_loss_fences_apply_and_replacement_recovers(self):
        workflow, job_id = self.approve()
        original = self.engine.move_furniture
        with WorkflowWorker(self.queue, self.model) as worker:
            def disconnect(*args):
                output = original(*args)
                worker.connection.close()
                return output
            self.engine.move_furniture = disconnect
            with self.assertRaises((DomainError, psycopg.Error)):
                worker.run_once()
        with WorkflowWorker(self.queue, self.model) as replacement:
            self.assertFalse(replacement.run_once())
        self.assertEqual(self.queue.job(self.project.project_id, job_id)["status"], "interrupted")
        self.assertEqual(self.store.get_project(self.project.project_id).head_revision_id, self.base.revision_id)

    def test_queued_cancel_and_unavailable_retry_limit(self):
        self.setup_project()
        job = self.queue.enqueue(self.project.project_id, "ANALYZE", {"source_text": "x"}, uuid4(), base=self.base.revision_id)
        self.queue.cancel(self.project.project_id, UUID(job["job_id"]))
        with WorkflowWorker(self.queue, self.model) as worker:
            self.assertFalse(worker.run_once())
        retry = self.queue.enqueue(self.project.project_id, "ANALYZE", {"source_text": "y"}, uuid4(), base=self.base.revision_id)
        self.model.extract.side_effect = DomainError("LOCAL_MODEL_UNAVAILABLE", "unavailable")
        with WorkflowWorker(self.queue, self.model) as worker:
            worker.run_once()
        result = self.queue.job(self.project.project_id, UUID(retry["job_id"]))
        self.assertEqual(result["attempts"], 2)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.model.extract.call_count, 2)

    def test_checksum_tampering_rejected_without_rewrite(self):
        self.statement("UPDATE schema_migrations SET checksum=%s WHERE version=2", ("0"*64,))
        with self.assertRaises(DomainError) as caught:
            self.store.migrate()
        self.assertEqual(caught.exception.code, "MIGRATION_CHECKSUM")
        self.assertEqual(self.statement("SELECT checksum FROM schema_migrations WHERE version=2")[0][0], "0"*64)

    def test_response_and_enqueue_rollback_together(self):
        workflow = self.analyze()
        from unittest.mock import patch
        with patch.object(self.queue, "enqueue", side_effect=DomainError("INJECTED", "fixture failure")):
            with self.assertRaises(DomainError):
                self.queue.respond(self.project.project_id, workflow.workflow_id, "TARGET",
                    {"global_id": self.fixture.target_id, "confirmed": True}, uuid4())
        self.assertEqual(workflow_from_data(self.queue.reviews(self.project.project_id)[0]), workflow)
        self.assertEqual(self.statement("SELECT count(*) FROM review_responses")[0][0], 0)

    def test_cross_project_and_unapproved_apply_are_rejected(self):
        workflow = self.analyze()
        foreign = self.store.create_project("Foreign")
        with self.assertRaises(DomainError):
            self.queue.respond(foreign.project_id, workflow.workflow_id, "TARGET",
                {"global_id": self.fixture.target_id, "confirmed": True}, uuid4())
        job = self.queue.enqueue(self.project.project_id, "APPLY", {}, uuid4(),
                                 base=self.base.revision_id, workflow_id=workflow.workflow_id)
        with WorkflowWorker(self.queue, self.model) as worker:
            worker.run_once()
        result = self.queue.job(self.project.project_id, UUID(job["job_id"]))
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error_code"], "TARGET_NOT_CONFIRMED")
        self.assertEqual(self.store.get_project(self.project.project_id).head_revision_id, self.base.revision_id)

    def test_stale_approved_job_cannot_publish(self):
        workflow, job_id = self.approve()
        # Another authorized request on the same head wins first.
        service = RenovationService(self.store, self.engine)
        competing = service.begin(replace(self.req, requirement_id=uuid4()))
        service.confirm_target(competing.workflow_id, self.fixture.other_id, True)
        competing = service.create_proposal(competing.workflow_id)
        service.approve_proposal(competing.workflow_id, competing.proposal.proposal_id,
                                 competing.proposal.fingerprint, True)
        winner = service.apply(competing.workflow_id, uuid4())
        with WorkflowWorker(self.queue, self.model) as worker:
            worker.run_once()
        result = self.queue.job(self.project.project_id, job_id)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error_code"], "STALE_PROPOSAL")
        self.assertEqual(self.store.get_project(self.project.project_id).head_revision_id, winner.revision_id)

    def test_import_job_validation_and_publication(self):
        self.setup_project()
        project = self.store.create_project("Upload fixture")
        artifact = self.artifacts.put_bytes(self.fixture.source())
        job = self.queue.enqueue(project.project_id, "IMPORT_IFC", {"artifact": data(artifact)}, uuid4())
        with WorkflowWorker(self.queue, self.model) as worker:
            worker.run_once()
        result = self.queue.job(project.project_id, UUID(job["job_id"]))
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(len(self.store.list_revisions(project.project_id)), 1)
        self.assertEqual(len([row for row in self.queue.jobs(project.project_id) if row["kind"] == "BUILD_VIEWER"]), 1)
