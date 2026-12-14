"""Collector fault injection. Socket creation is forbidden, even on loopback."""
import copy
import os
import shutil
import unittest
from unittest.mock import MagicMock, patch
import uuid

import collector09 as ledger


PLAN = [f"call-{n:03}" for n in range(396)]
FIRST, SECOND = PLAN[:2]
FREEZE = {k: ledger._sha(k.encode()) for k in sorted(ledger._REQUIRED)}
BODY = ledger.tr.payload(ledger.tr.MODEL27,
                         [{"role": "system", "content": "수집기 단위 시험"},
                          {"role": "user", "content": "테스트"}], 101)


def wire(**changes):
    return ledger.encode(dict(dict(model=ledger.tr.MODEL27, done=True, done_reason="stop",
                                   prompt_eval_count=19, eval_count=12,
                                   message=dict(content="mock", role="assistant")), **changes))


class CollectorTests(unittest.TestCase):
    def setUp(self):
        # Use the same safe directory creation as production, under a private test tree.
        run_parts = (*ledger._RUNS[:3], "collector-tests", uuid.uuid4().hex)
        self.root = ledger._SOURCE.joinpath(*run_parts)
        self.folder = self.root / "trial" / "collector"
        for mock in (patch.object(ledger, "_RUNS", run_parts),
                     patch("socket.socket", side_effect=AssertionError("real socket"))):
            mock.start()
            self.addCleanup(mock.stop)
        client_factory = patch.object(ledger.http.client, "HTTPConnection", autospec=True)
        self.factory = client_factory.start()
        self.addCleanup(client_factory.stop)
        self.client = self.factory.return_value
        self.client.sock = MagicMock()
        self.reply = self.client.getresponse.return_value.__enter__.return_value
        self.reply.status = 200
        self.reply.length = None
        self.reply.read.return_value = wire()
        self.addCleanup(self._clear_test_tree)

    def _clear_test_tree(self):
        if self.root.exists():
            self.assertEqual(self.root, self.root.resolve())
            shutil.rmtree(self.root)

    def live(self, create=False, guard=lambda: True):
        return ledger.Collector("trial", FREEZE, PLAN, guard=guard, create=create)

    def replay(self, fingerprints=FREEZE, plan=PLAN):
        return ledger.Collector("trial", fingerprints, plan)

    def test_wire_single_lease_restart_and_read_only(self):
        with self.live(create=True) as c:
            with self.assertRaises(BlockingIOError), self.live():
                pass
            with self.assertRaises(BlockingIOError), self.replay():
                pass
            first = c.call(FIRST, BODY)
            self.assertEqual((first["stage"], first["text"]), ("ok", "mock"))
            self.assertEqual(c.request(FIRST), ledger.encode(BODY))
            self.assertEqual(c.response(FIRST), wire())
            self.assertEqual(c.summary()["calls"], 1)
            self.assertEqual(c.summary()["next"], SECOND)
            self.assertEqual(c.call(FIRST, BODY), first)
            self.assertEqual(c.skip(SECOND, "no definition")["calls"], 0)
        with self.live(guard=MagicMock(side_effect=AssertionError("extra guard"))) as c:
            self.assertEqual(c.call(FIRST, BODY), first)
            with self.assertRaises(ValueError):
                c.call(SECOND, BODY)
        files = {p.name: p.stat().st_mtime_ns for p in self.folder.iterdir()}
        with self.replay() as c:
            self.assertEqual(c.call(FIRST, BODY), first)
            self.assertEqual(c.skip(SECOND, "no definition")["stage"], "skipped")
            self.assertEqual(c.result(FIRST), first)
            with self.assertRaises(PermissionError):
                c.call(PLAN[2], BODY)
            with self.assertRaises(ValueError):
                c.skip(PLAN[2], "no definition")
        self.assertEqual(files, {p.name: p.stat().st_mtime_ns for p in self.folder.iterdir()})
        self.factory.assert_called_once_with("127.0.0.1", 11506, timeout=100)
        self.client.connect.assert_called_once()
        self.client.request.assert_called_once_with("POST", "/api/chat", ledger.encode(BODY),
                                                    {"Content-Type": "application/json"})
        self.client.close.assert_called_once()

    def test_guard_and_prepared_request(self):
        with self.live(create=True, guard=lambda: None) as c:
            with self.assertRaises(PermissionError):
                c.call(FIRST, BODY)
        with self.replay() as c:
            self.assertEqual(c.summary()["processed"], 0)
            self.assertEqual(c.summary()["calls"], 0)
            with self.assertRaises(LookupError):
                c.result(FIRST)
        with self.live() as c:
            altered = copy.deepcopy(BODY)
            altered["messages"][1]["content"] = "altered"
            with self.assertRaises(ValueError):
                c.call(FIRST, altered)
            self.factory.assert_not_called()
            self.assertEqual(c.call(FIRST, BODY)["stage"], "ok")

    def test_connection_error_response_loss_and_short_read_never_retry(self):
        with self.live(create=True) as c:
            self.client.connect.side_effect = ConnectionRefusedError()
            self.assertEqual(c.call(FIRST, BODY)["stage"], "transport")
            self.client.connect.side_effect = None
            self.client.getresponse.side_effect = TimeoutError()
            self.assertEqual(c.call(SECOND, BODY)["stage"], "uncertain")
            self.client.getresponse.side_effect = None
            self.reply.length = 2 * len(wire())
            self.assertEqual(c.call(PLAN[2], BODY)["stage"], "uncertain")
            self.assertEqual(c.response(PLAN[2]), wire())
            self.reply.length = None
            self.client.request.side_effect = BrokenPipeError()
            self.assertEqual(c.call(PLAN[3], BODY)["stage"], "uncertain")
        with self.live() as c:
            for key in PLAN[:4]:
                self.assertIsNone(c.call(key, BODY)["text"])
            self.assertEqual(c.summary()["uncertain"], PLAN[1:4])
            self.assertEqual(c.summary()["calls"], 4)
        self.assertEqual(self.client.connect.call_count, 4)
        self.assertEqual(self.client.request.call_count, 3)

    def test_interruption_before_receipt_and_after_durable_receipt(self):
        with self.live(create=True) as c:
            self.reply.read.side_effect = KeyboardInterrupt
            with self.assertRaises(KeyboardInterrupt):
                c.call(FIRST, BODY)
        self.reply.read.side_effect = None
        with self.live() as c:
            self.assertEqual(c.call(FIRST, BODY)["stage"], "uncertain")
            publish = c._publish

            def crash_after_publish(name, raw):
                publish(name, raw)
                if name.endswith(".receipt"):
                    raise KeyboardInterrupt

            with patch.object(c, "_publish", crash_after_publish), self.assertRaises(KeyboardInterrupt):
                c.call(SECOND, BODY)
        with self.replay() as c:
            self.assertEqual(c.call(SECOND, BODY)["stage"], "ok")
            self.assertEqual(c.summary()["uncertain"], [FIRST])
            self.assertEqual(c.summary()["calls"], 2)
        self.assertEqual(self.client.request.call_count, 2)

    def test_invalid_replies_and_limits(self):
        with self.live(create=True) as c:
            for key, data, stage in zip(PLAN, [
                    b"bad JSON", wire(done=False), wire(done_reason="length"),
                    wire(eval_count=2049), wire(prompt_eval_count=16384),
                    wire(model="wrong"), wire(message=dict(content="", role="system"))],
                    ["transport", "transport", "truncated", "transport", "transport",
                     "transport", "transport"]):
                self.reply.read.return_value = data
                self.assertEqual(c.call(key, BODY)["stage"], stage)
                self.assertEqual(c.response(key), data)
            self.reply.status = 307
            self.reply.read.return_value = wire()
            self.assertEqual(c.call(PLAN[7], BODY)["stage"], "transport")
        self.assertEqual(self.client.request.call_count, 8)

    def test_plan_and_payload_drift(self):
        for plan in (PLAN[:-1], PLAN + ["extra"], PLAN[:-1] + [FIRST]):
            with self.assertRaises(ValueError):
                self.replay(plan=plan)
        with self.live(create=True) as c:
            with self.assertRaises(PermissionError):
                c.call(SECOND, BODY)
            for change in ({"think": True}, {"stream": True}, {"model": "remote"},
                           {"messages": BODY["messages"][:1]}, {"messages": [
                               dict(BODY["messages"][0], images=[]), BODY["messages"][1]]},
                           {"options": dict(BODY["options"], seed=102)},
                           {"options": dict(BODY["options"], num_ctx=8192)},
                           {"options": dict(BODY["options"], temperature=.4)}):
                with self.assertRaises(ValueError):
                    c.call(FIRST, dict(BODY, **change))
            self.factory.assert_not_called()
            c.call(FIRST, BODY)
        for k in FREEZE:
            with self.assertRaises(ValueError), self.replay(dict(FREEZE, **{k: "changed"})):
                pass
        with self.assertRaises(ValueError), self.replay(plan=PLAN[::-1]):
            pass
        with self.assertRaises(FileExistsError), self.live(create=True):
            pass

    def test_hard_ceiling_after_restart(self):
        # Refusals count against the budget even when no HTTP request could leave.
        self.client.connect.side_effect = ConnectionRefusedError()
        with self.live(create=True) as c:
            for key in PLAN[:3]:
                c.call(key, BODY)
        with self.live() as c:
            for key in PLAN:
                c.call(key, BODY)
            self.assertEqual(c.summary()["calls"], 396)
            self.assertEqual(c.summary()["remaining"], 0)
            with self.assertRaises(ValueError):
                c.call("extra", BODY)
        self.assertEqual(self.client.connect.call_count, 396)
        self.client.request.assert_not_called()

    def test_checkpoint_drift_under_lock_fails_before_send(self):
        with self.live(create=True) as c:
            (self.folder / "checkpoint.json").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                c.call(FIRST, BODY)
        self.factory.assert_not_called()

    def test_posthoc_tampering(self):
        with self.live(create=True) as c:
            c.call(FIRST, BODY)
        for target in self.folder.iterdir():
            raw = target.read_bytes()
            target.write_bytes(raw.replace(b"mock", b"m0ck") if b"mock" in raw else raw + b"!")
            with self.assertRaises(ValueError), self.replay():
                pass
            target.write_bytes(raw)

    def test_confined_paths_and_partial_files(self):
        for run in (".", "..", "../x", "/tmp", "x/y"):
            with self.assertRaises(ValueError):
                ledger.Collector(run, FREEZE, PLAN)
        with self.live(create=True) as c:
            c.call(FIRST, BODY)
        (self.folder / (".partial-" + "a" * 32)).write_bytes(b"incomplete")
        with self.replay() as c:
            self.assertEqual(c.summary()["calls"], 1)
        (self.root / "linked").symlink_to(self.folder.parent, target_is_directory=True)
        with self.assertRaises(OSError), ledger.Collector("linked", FREEZE, PLAN):
            pass
        request = self.folder / "000.request.json"
        other = self.root / "other"
        request.rename(other)
        request.symlink_to(other)
        with self.assertRaises(OSError), self.replay():
            pass
        request.unlink()
        os.link(other, request)
        with self.assertRaises(ValueError), self.replay():
            pass
        self.assertEqual(other.read_bytes(), ledger.encode(BODY))
        self.client.request.assert_called_once()


if __name__ == "__main__":
    unittest.main()
