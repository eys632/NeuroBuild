"""In-memory adapter checks. No worker, observer, service or CAD job is started."""
from contextlib import nullcontext
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

if __package__:
    from . import cad09b as adapter
else:
    import cad09b as adapter


def sample(aids, side="a"):
    g = next(iter(aids.NEW_PAIRS))
    key = g + "-101"
    b = dict(group=g, cohort="new", seed=101, key=key)
    s = dict(arm="B", key=key+"-B"+side, r_key=key+"-BR"+side, g_key=key+"-BG"+side,
             side=side, case=aids.PAIR[g][int(side == "b")],
             submitted=dict(doc=None, errors={"G": "syntax"}))
    return b, s


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.root = adapter.ROOT
        self.linux, self.session, self.aids = adapter._runtime(self.root)

    def test_isolation_and_unmodified_worker_contract(self):
        linux, session = self.linux, self.session
        self.assertIsNot(sys.modules.get("linux09"), linux)
        self.assertIsNot(sys.modules.get("session09"), session)
        self.assertEqual(linux.LAB, self.root)
        self.assertIs(session._directory, linux._directory)
        self.assertEqual(linux.HERE, adapter.SOURCE)
        self.assertEqual(linux.cad_paths.__globals__["LAB"].name, "09")
        self.assertEqual((linux.TIMEOUT, linux.CAP_MIB), (25, 2560))
        grader = session.__builtins__["__import__"]("grader09")
        self.assertIs(grader.linux, linux)
        self.assertIs(grader._engine().job, linux.job)
        with self.assertRaises(ValueError):
            linux._directory(self.root.parent)
        with self.assertRaises(ValueError):
            linux._publish(self.root.parent / "forbidden", b"")

    def test_input_guard(self):
        b, s = sample(self.aids)
        for change in (dict(arm="A"), dict(key="../test"), dict(side="b"), dict(g_key="other")):
            with self.assertRaises(ValueError):
                adapter._assignments([(b, dict(s, **change))], self.aids)
        with self.assertRaises(ValueError):
            adapter._assignments([(b, s), (b, s)], self.aids)
        with self.assertRaises(ValueError):
            adapter.run(self.root.parent, "primary", [(b, s)])
        with self.assertRaises(ValueError):
            adapter.run(self.root, "other", [(b, s)])

    def test_shared_slots_read_only(self):
        with patch.object(Path, "resolve", lambda p, **kw: p), \
                patch.object(adapter.os, "open", side_effect=FileNotFoundError) as opened:
            with self.assertRaises(FileNotFoundError):
                with adapter._slot(self.linux, self.root):
                    self.fail()
            self.assertFalse(opened.call_args.args[1] &
                             (adapter.os.O_CREAT | adapter.os.O_WRONLY | adapter.os.O_RDWR))

    def test_two_passes_and_input_drift_without_io(self):
        linux, session, aids = self.linux, self.session, self.aids
        memory = {}
        def record(path, item):
            if path in memory:
                self.assertEqual(memory[path], item)
            memory[path] = item

        items = [sample(aids, s) for s in "ab"]
        session.record = record
        session.lease = lambda folder: nullcontext(folder)
        session._directory = linux._directory = lambda path: path
        linux._read_json = lambda path: memory[path]
        linux._read = lambda path: session.encode(memory[path])
        linux.job = lambda *a: self.fail("unexpected CAD call")
        with patch.object(adapter, "_runtime", return_value=(linux, session, aids)), \
                patch.object(Path, "exists", return_value=False):
            with self.assertRaises(KeyError):
                adapter.run(self.root, "replay", items)
            first = adapter.run(self.root, "primary", items)
            replay = adapter.run(self.root, "replay", items)
            self.assertEqual(first, replay)
            self.assertEqual([r["stage"] for r in replay["rows"]], ["syntax", "syntax"])
            self.assertTrue(all(path.is_relative_to(self.root) for path in memory))
            with self.assertRaises(ValueError):
                adapter.run(self.root, "replay", items[::-1])

    def test_replay_comparison_ignores_only_times(self):
        def fingerprint(**kw):
            return adapter._summary(self.session, [kw], "same")["stable"]
        first = fingerprint(cad_seconds=1, proof="a")
        self.assertEqual(first, fingerprint(cad_seconds=2, proof="a"))
        self.assertNotEqual(first, fingerprint(cad_seconds=1, proof="b"))


if __name__ == "__main__":
    unittest.main()
