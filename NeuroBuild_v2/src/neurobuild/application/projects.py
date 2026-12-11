"""Browser-facing application facade. HTTP never mutates IFC or review records."""

from hashlib import sha256
from uuid import UUID, uuid5

from neurobuild.application.workflow import RenovationService
from neurobuild.application.workflow_codec import data, workflow_from_data
from neurobuild.domain.errors import DomainError


MAX_UPLOAD_BYTES = 20 * 1024 * 1024


class ProjectApplication:
    def __init__(self, repository):
        self.repository = repository
        self.store = repository.store

    def revision(self, project_id, revision_id):
        revision = self.store.get_revision(revision_id)
        if revision.project_id != project_id:
            raise DomainError("PROJECT_MISMATCH", "Revision belongs to another project")
        return revision

    def upload(self, project_id, request_key, source):
        self.store.get_project(project_id)
        if (not 0 < len(source) <= MAX_UPLOAD_BYTES or not source.lstrip().startswith(b"ISO-10303-21;")):
            raise DomainError("INVALID_UPLOAD", "A supported IFC STEP file within the size limit is required")
        # Stable upload identity makes a retried HTTP upload return its same job.
        upload_id = uuid5(project_id, "upload:" + str(request_key))
        artifact = RenovationService(self.store, self.repository.engine)._finalize(source, upload_id)
        return self.repository.enqueue(project_id, "IMPORT_IFC", {"artifact": data(artifact)}, request_key)

    def analyze(self, project_id, revision_id, source_text, axis_convention, request_key):
        self.revision(project_id, revision_id)
        return self.repository.enqueue(project_id, "ANALYZE", {
            "source_text": source_text, "axis_convention": axis_convention,
        }, request_key, base=revision_id)

    def snapshot(self, project_id):
        project = self.store.get_project(project_id)
        revisions = self.store.list_revisions(project_id)
        with self.store._connection() as conn:
            viewers = {row["revision_id"]: row for row in conn.execute(
                "SELECT v.revision_id,v.source_sha256,v.objects FROM viewer_artifacts v "
                "JOIN revisions r USING(revision_id) WHERE r.project_id=%s", (project_id,))}
        reviews = self.repository.reviews(project_id)
        for review in reviews:
            workflow = workflow_from_data(review)
            review["proposal_fingerprint"] = workflow.proposal.fingerprint if workflow.proposal else None
            operation = workflow.requirement.operation
            review["movement_metres"] = ({"dx": str(operation.dx.metres), "dy": str(operation.dy.metres)}
                                          if operation else None)
        return {"project": data(project), "revisions": [dict(data(revision),
                viewer={"ready": revision.revision_id in viewers,
                        "objects": viewers.get(revision.revision_id, {}).get("objects", [])}) for revision in revisions],
                "reviews": reviews, "jobs": self.repository.jobs(project_id)}

    def download(self, project_id, revision_id):
        return self.store.artifacts.read_bytes(self.revision(project_id, revision_id).artifact)

    def viewer(self, project_id, revision_id):
        self.revision(project_id, revision_id)
        with self.store._connection() as conn:
            row = conn.execute("SELECT * FROM viewer_artifacts WHERE revision_id=%s", (revision_id,)).fetchone()
            if row is None:
                raise DomainError("VIEWER_NOT_READY", "Viewer conversion has not completed")
            return row
