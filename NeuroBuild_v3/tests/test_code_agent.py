from pathlib import Path
import json
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from backend import code_agent as agent


class SubmissionContractTests(TestCase):
    def test_only_one_complete_public_submission_is_extracted(self):
        source = "print(42)"
        self.assertEqual(agent.extract_code("```python\n" + source + "\n```"), source + "\n")
        cases = ["", "print(42)", "{}", "NEED_INFO: Select an object.", "```python\nx=1",
                 "```python\nx=1\n```\n```python\ny=2\n```"]
        for response in cases:
            with self.subTest(response=response), self.assertRaises(agent.StageError):
                agent.extract_code(response)

    def test_unapproved_revision_fails_before_job_creation(self):
        data = b"synthetic"
        approved = {"input_sha256": agent.digest(data), "revision":"r1", "selected_ids":[]}
        with patch.object(agent.agent_evaluation, "prepare_cases", return_value={"A": approved}):
            with self.assertRaises(ValueError):
                agent.Trial(None, "A", {**approved, "input_ifc":b"different"}, 1, "batch", 1)

    def test_only_completed_public_content_is_returned_to_the_recorder(self):
        model = object.__new__(agent.LocalModel)
        model.identity = {"name":"contract-test", "digest":"pinned"}
        public_code = "```python\nprint(42)\n```"
        cases = [("length", public_code, ""), ("stop", "unframed fixture", ""),
                 ("stop", public_code, public_code)]
        for reason, body, expected in cases:
            with self.subTest(reason=reason, body=body):
                reply = {"model":"contract-test", "done":True, "done_reason":reason,
                         "message":{"content":body, "thinking":"excluded fixture"}}
                resident = {"models":[{"digest":"pinned","size_vram":100,"context_length":1000}]}
                with patch.object(model, "request", side_effect=[reply, resident]):
                    actual, metrics = model.chat([], 1, 50)
                self.assertEqual(actual, expected)
                self.assertNotIn("excluded fixture", json.dumps(metrics))

    def test_second_readiness_failure_prevents_execution_and_preserves_submission(self):
        data = b"synthetic"
        case = {"input_sha256":agent.digest(data), "input_ifc":data, "revision":"r1", "selected_ids":[],
                "request":"a synthetic request", "conditions":""}
        model = Mock(identity={"name":"contract-test"})
        with TemporaryDirectory() as directory, patch.object(agent, "ARCHIVE", Path(directory)), \
             patch.object(agent.agent_evaluation, "prepare_cases", return_value={"A":case}), \
             patch.object(agent, "preflight", side_effect=[{}, RuntimeError("offline")]), \
             patch.object(agent.sandbox, "run_code") as execute:
            trial = agent.Trial(model,"A",case,1,"batch",1)
            code = "print('example')\n"
            with patch.object(trial, "generate", return_value=code):
                record = trial.run(None)
            execute.assert_not_called()
            self.assertEqual(record["status"], "preflight_failed")
            self.assertEqual(record["code_sha256"], agent.digest((trial.path / "code.py").read_bytes()))
