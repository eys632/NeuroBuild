"""No HTTP, device, study material, model, or real ledger."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import probe
import policy
from test_policy import sample, WORKER, SHELL, DESKTOP, RUNNER
from integrity import TestOpaqueInputs

Stop = probe.dw.Stop


class Budget(unittest.TestCase):
    def test_packet_limits(self):
        items = probe.deck()
        self.assertEqual(len(items), 4)
        self.assertEqual(len({b for b,_ in items}), 4)
        for n,(b,key) in enumerate(items):
            doc = probe.decode(b)
            self.assertEqual((doc["model"],doc["keep_alive"],doc["stream"]),
                             (probe.MODEL, "15m", False))
            if not n:
                self.assertEqual(doc["messages"], [])
                self.assertIsNone(key)
            else:
                self.assertFalse(doc["think"])
                self.assertEqual(len(doc["messages"]), 1)
                self.assertEqual(doc["options"], dict(num_predict=2048, num_ctx=16384,
                    temperature=.2, top_p=.9, seed=101*n))
                self.assertGreater(len(key), 80)

    def test_no_retry_or_spoof(self):
        load, question = [pair[0] for pair in probe.deck()[:2]]
        with patch.object(probe, "save", side_effect=FileExistsError) as save:
            with self.assertRaises(FileExistsError):
                probe.reservation(Path("."), 0, load, 0)
            for n,body,confirmed in [(0,question,0),(1,question,0),(4,question,4),(-1,load,-1)]:
                with self.assertRaises(Stop):
                    probe.reservation(Path("."), n, body, confirmed)
            self.assertEqual(save.call_count, 1)

    def test_load_and_wrong_answer(self):
        load = dict(model=probe.MODEL, done=True, done_reason="load")
        self.assertTrue(probe.grade(load, None)["load_only"])
        for kw in (dict(eval_count=1), dict(message=dict(content="x")), dict(done=False)):
            with self.assertRaises(Stop):
                probe.grade(dict(load, **kw), None)
        reply = dict(load, done_reason="stop", eval_count=2, eval_duration=10**9,
                     prompt_eval_count=1, message=dict(role="assistant", content="no"))
        self.assertEqual(probe.grade(reply, "yes")["correct"], False)
        self.assertEqual(probe.grade(reply, "no")["tps"], 2)

    def test_two_verified_worker_exits_and_unverified_exit(self):
        job = object.__new__(policy.Family)
        job.pid, job.events, job.births = 9, [], {7: (), 8: ()}
        job.pids = Mock(side_effect=[[9,8,7],[9,8],[9,8],[9],[9]])
        job.dead = Mock(return_value=True)
        with patch.object(probe.dw.Job, "family", side_effect=[PermissionError(),
                PermissionError(), {9:dict(creation=10)}]), patch.object(policy, "processes",
                return_value={9:(10, policy.os.getpid(), 1, "ollama.exe")}):
            self.assertEqual(set(job.family()), {9})
            self.assertEqual(len(job.events), 2)
        job.pids = Mock(side_effect=[[9,6]] + [[9]]*16)
        with patch.object(probe.dw.Job, "family", side_effect=PermissionError()):
            with self.assertRaisesRegex(Stop, "ambiguous"):
                job.family()

    def test_cuda_logs(self):
        log = ('msg="inference compute" library=CUDA filter_id=test\ndefault context\n'
               'using device CUDA0\noffloaded 65/65 layers to GPU\nPOST "/api/chat"')
        probe.backend(log, "test", True, 1)
        for bad in (log+" library=Vulkan", log.replace("65/65","62/65"), log+" CUDA error",
                    log.replace("test","other"), log+'\nPOST "/api/chat"'):
            with self.assertRaises(Stop):
                probe.backend(bad, "test", True, 1)

    def test_kernel_accounting_is_not_user_compute(self):
        row = sample()
        system = (1, 0, 0, "System")
        row["identities"][4] = system
        row["engine_pids"].append(4)
        row["engine"][4] = {"Cuda": .07}
        known = {SHELL:DESKTOP, 4:system}
        with self.assertRaises(Stop):
            policy.audit_external(row, known, {}, {})
        policy.audit_external(row, known, {}, {}, [5])
        row["engine"][4] = {"Cuda": 1.1}
        with self.assertRaises(Stop):
            policy.audit_external(row, known, {}, {}, [5])
        row["engine"][4] = {"Cuda": .07}
        row["card"]["compute"][4] = None
        row["card"]["graphics"].append(4)
        with self.assertRaises(Stop):
            policy.audit_external(row, known, {}, {}, [5])


if __name__ == "__main__":
    unittest.main()
