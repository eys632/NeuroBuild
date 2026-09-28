"""Small, redacted operational snapshot; no environment dumps or model text."""

import json
import shutil
import time
from urllib.request import build_opener, ProxyHandler

from neurobuild.domain.errors import DomainError
from .local_model import _NoRedirect, _endpoint


class Operations:
    def __init__(self, repository, state_dir, settings):
        self.repository, self.state_dir, self.settings = repository, state_dir, settings
        self.last_model_probe, self.model_state = 0, "unknown"

    def snapshot(self):
        settings, store = self.settings, self.repository.store
        result = {"api": "ready", "db": "unavailable", "worker": "unknown",
                  "profile": settings["profile"], "model_id": settings["runtime"]["model_id"],
                  "model_quality": "NOT_HUMAN_VERIFIED", "native_hard_timeout": False,
                  "running_cancellation": False, "automatic_uncertain_apply_retry": False}
        try:
            with store._connection() as conn:
                acquired = conn.execute("SELECT pg_try_advisory_lock(hashtext('neurobuild:worker'),hashtext(%s)) AS owned", (store.schema,)).fetchone()["owned"]
                if acquired:
                    conn.execute("SELECT pg_advisory_unlock(hashtext('neurobuild:worker'),hashtext(%s))", (store.schema,))
                result.update(db="ready", worker="running" if not acquired else "stopped")
                result["storage"] = conn.execute("SELECT (SELECT count(*) FROM revisions) AS revisions, "
                    "(SELECT count(*) FROM artifacts) AS registered_ifc_artifacts, "
                    "(SELECT coalesce(sum(size_bytes),0)::bigint FROM artifacts) AS registered_ifc_bytes, "
                    "(SELECT count(*) FROM viewer_artifacts) AS viewers").fetchone()
            result["jobs"] = self.repository.jobs()
        except DomainError:
            result["jobs"] = []
        usage = shutil.disk_usage(self.state_dir)
        result["disk"] = {"free_bytes": usage.free, "total_bytes": usage.total, "automatic_cleanup": False}
        if time.monotonic() - self.last_model_probe > 5:
            self.last_model_probe = time.monotonic()
            base = settings["network"]["model_server_url"].rstrip("/")
            try:
                _endpoint(base)  # Existing local-only URL gate; no redirects/proxy.
                with build_opener(ProxyHandler({}), _NoRedirect()).open(base + "/v1/models", timeout=2) as response:
                    info = json.loads(response.read(65536))
                alias = settings["runtime"]["served_model_name"]
                self.model_state = "ready" if any(item.get("id") == alias for item in info.get("data", [])) else "model_mismatch"
            except Exception:
                self.model_state = "unavailable"
        result["model"] = self.model_state
        return result
