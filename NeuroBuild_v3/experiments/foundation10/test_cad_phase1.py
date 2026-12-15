"""Offline interval and injected transport checks. Never invoke a CAD executable."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __package__:
    from . import cad10 as cad
else:
    import cad10 as cad


reader = cad.reader


class Sections(unittest.TestCase):
    def test_empty_line_and_partial_residual(self):
        boxes = [[0, 0, -4, 2, 3, 9], [6, 0, -4, 8, 3, 9]]
        probes = list(reader.probes(boxes))
        through = [(a, p, spans) for a, p, spans in probes if a == 2 and not spans]
        self.assertEqual(len(through), 5)
        evidence = reader.ray(*through[0], [[-6, -3.5], [6, 6.1]], reader.envelope(boxes))
        self.assertAlmostEqual(evidence["residual"], .6)
        self.assertEqual(evidence["gap"], 0)
        self.assertIsNone(evidence["endpoint_error"])
        self.assertTrue(evidence["through"])

    def test_split_seams_do_not_change_intervals(self):
        self.assertEqual(reader.merged([(4, 9), (-7, 2), (2, 4)]), [[-7, 9]])
        actual = [[2, 3], [5, 7], [7, 8]]
        hit = reader.ray(0, [0, 0, 0], [[2, 3], [5, 8]], actual, [0, 0, 0, 9, 1, 1])
        self.assertEqual((hit["missing"], hit["extra"], hit["endpoint_error"]), ([], [], 0))

    def test_shift_and_internal_void(self):
        data = reader.ray(1, [4, 0, 3], [[-10, -5], [1, 8]],
                          [[-9, -4], [-2, 7]], [1, -10, 0, 9, 8, 4])
        self.assertEqual(data["missing"], [[-10, -9], [7, 8]])
        self.assertEqual(data["extra"], [[-5, -4], [-2, 1]])
        self.assertEqual((data["gap"], data["residual"], data["endpoint_error"]), (1, 4, 3))

    def test_partitions_are_validated_before_measurement(self):
        cad._targets({"j": [[-3, 2, 3, 1, 4, 5], [1, 2, 3, 2, 4, 5]]})
        for boxes in ([], [[1, 0, 0, 1, 2, 3]], [[0, 0, 0, 3, 3, 3], [2, 2, 2, 4, 4, 4]]):
            with self.assertRaises(cad.ToolError):
                cad._targets({"o": boxes})
        with self.assertRaises(cad.ToolError):
            cad._targets({"u": [reader.PROTECTED]})

    def test_wrong_root_and_foreign_parent(self):
        state = cad.LAB / "test" / "phase2" / "calibration" / "id" / "start"
        self.assertEqual(cad._folder(state), state)
        with patch.object(cad, "_isolated", side_effect=AssertionError("no live setup")):
            for path in [cad.LAB, Path("local"), cad.LAB / "test/phase1/calibration/id/start",
                         cad.LAB / "test/phase2/calibration/../start"]:
                with self.assertRaises(cad.ToolError):
                    cad.run(path, [], {}, {})
            with self.assertRaises(cad.ToolError):
                cad.run(state, [], {}, {}, previous=state.parent.parent / "other" / "x")


class FakeJobs:
    """Write only small, inert evidence records under the designated temporary folder."""

    def __init__(self, linux):
        self.linux = linux
        self.calls = []
        self.protected = b"protected-placeholder"
        self.failure = False
        self.on_call = None
        self.repeat_pid = False

    def __call__(self, folder, script, inputs):
        linux = self.linux
        self.calls.append((script, inputs))
        key = f"{len(self.calls):032x}"
        wd = folder / "work" / key
        wd.mkdir(parents=True, mode=0o700)
        if self.on_call:
            self.on_call()
        pid = 1 if self.repeat_pid else len(self.calls)
        def publish(name, value):
            data = value if type(value) is bytes else linux._encode(value)
            linux._publish(wd/name, data)
            return linux._sha(data)

        files = {n: publish(n, v) for n, v in {**inputs, **linux._sources(script, inputs)}.items()}
        report = dict(pid=pid, version=cad.VERSION)
        if script == "worker.py":
            report.update(status="ok", flags={})
            document = linux._read_json(wd/"document.json")
            document["inputs"].update(inputs["edit.json"])
            if self.failure:
                report.update(status="guard", error="synthetic", flags={"flag": {"ok": False}})
                output = {}
            else:
                output = {"o.brep": b"placeholder", "u.brep": self.protected, "next.json": document}
            output["engine-log.json"] = report
        else:
            objects = {}
            for name in ("u", "o"):
                objects[name] = dict(sha256=files[name+".brep"], valid=True, closed=True, solids=1,
                                     volume=9.e6, bbox=reader.PROTECTED, missing=0, extra=0,
                                     residual=0, gap=0, angle=0)
            report.update(objects=objects)
            output = {"observation.json": report}
        limits = dict(pid=pid, landlock=3, seccomp=True, cap_mib=2560,
                      file_bytes=32 << 20, cpu_seconds=25)
        publish("limits.json", limits)
        publish("access.json", [[script, "read", True]])
        publish("job.json", dict(job=True, script=script, access_ok=True, code=0, unchanged=True,
                                 files=files, outputs={n: publish(n, v) for n, v in output.items()},
                                 limits=limits, pid=pid, timeout=25, cap_mib=2560,
                                 bootstrap_sha256=linux._sha(linux._read(linux.HERE/"worker09.py"))))
        return key, ""


class SimulatedBridge(unittest.TestCase):
    def setUp(self):
        tmp = Path(os.environ.get("TMPDIR", ""))
        if not tmp.is_absolute() or not tmp.is_relative_to(cad.LAB) or tmp.resolve() != tmp:
            self.skipTest("set TMPDIR to a dedicated local study 10 scratch directory")
        directory = TemporaryDirectory(dir=tmp)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.linux = cad._isolated(self.root)
        self.jobs = FakeJobs(self.linux)
        self.linux.job = self.jobs
        self.linux._invoke = lambda *args: self.fail("real runner unavailable")
        self.rows = [["placeholder", ["+", "@p", 1]]]
        self.targets = {"o": [[-4, -1, 2, 6, 8, 9]]}

    def simulate(self, state="start", p=1, q=2, prior=None):
        return cad._run(self.linux, self.root/state, self.rows, dict(p=p, q=q),
                        self.targets, self.root/prior if prior else None)

    def test_isolation_split_and_resume(self):
        out = self.simulate()
        self.assertEqual(list(out), ["o"])
        self.assertEqual(self.simulate(), out)
        self.assertEqual(len(self.jobs.calls), 2)
        self.assertEqual(set(self.jobs.calls[0][1]), {"document.json", "edit.json"})
        self.assertEqual(set(self.jobs.calls[1][1]), {"o.brep", "u.brep", "expected.json"})
        self.simulate("p", p=5, prior="start")
        self.assertEqual(self.jobs.calls[2][1]["edit.json"], {"p": 5})
        self.assertEqual(self.jobs.calls[2][1]["document.json"],
                         self.jobs.calls[0][1]["document.json"])
        with self.assertRaises(cad.ToolError):
            self.simulate("two", p=5, q=6, prior="start")
        with self.assertRaises(cad.ToolError):
            self.simulate("p", p=8, prior="start")

    def test_previous_file_changed_even_on_guard(self):
        self.simulate()
        path = self.root/"start"/"work"/f"{1:032x}"/"o.brep"
        self.jobs.failure = True
        self.jobs.on_call = lambda: path.write_bytes(b"changed synthetic output")
        with self.assertRaisesRegex(cad.ToolError, "previous state changed"):
            self.simulate("edit", p=3, prior="start")

    def test_guard_evidence_not_a_success(self):
        self.jobs.failure = True
        with self.assertRaises(cad.DesignError) as cm:
            self.simulate()
        self.assertEqual(cm.exception.stage, "guard")
        self.assertFalse(cm.exception.flags["flag"]["ok"])
        self.assertEqual(len(self.jobs.calls), 1)

    def test_protected_and_reader_checks(self):
        self.simulate()
        self.jobs.protected = b"changed"
        with self.assertRaisesRegex(cad.ToolError, "protected body changed"):
            self.simulate("protected", p=3, prior="start")
        self.jobs.repeat_pid = True
        with self.assertRaisesRegex(cad.ToolError, "independent reader"):
            self.simulate("pid")

    def test_missing_comparison_on_accepted_state(self):
        self.rows.append(["gate", [">", "@q", 0]])
        with self.assertRaisesRegex(cad.ToolError, "comparison mismatch"):
            self.simulate()

    def test_changed_evidence_fails_before_reuse(self):
        self.simulate()
        job = self.root/"start"/"work"/f"{2:032x}"/"observation.json"
        job.write_bytes(b"{}")
        with self.assertRaisesRegex(cad.ToolError, "changed artifact"):
            self.simulate()


if __name__ == "__main__":
    unittest.main()
