"""Exercise real Linux restrictions. These are isolated probes, not CAD results."""
import errno
import hashlib
import json
import os
import signal
import unittest
from unittest.mock import patch
import uuid

import linux09 as runner


class IsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = runner._directory(runner.LAB / "linux-tests" / uuid.uuid4().hex)
        print("Linux evidence:", cls.root, flush=True)

    def sample(self, mode, *, ok=False, timeout=runner.TIMEOUT):
        key, err = runner.probe(self.root, mode, timeout)
        path = self.root / "work" / key
        job = json.loads((path / "job.json").read_bytes())
        self.assertEqual(job.get("error", ""), err)
        self.assertEqual(bool(err), not ok, job)
        self.assertEqual(job["access_ok"], ok, job)
        self.assertTrue(job["job"] and job["unchanged"], job)
        self.assertEqual(job["limits"]["pid"], job["pid"])
        self.assertEqual(job["files"]["test.json"], hashlib.sha256((path / "test.json").read_bytes()).hexdigest())
        with self.assertRaises(ProcessLookupError):
            os.killpg(job["pid"], 0)
        return path, job

    def test_kernel(self):
        path, job = self.sample("limits", ok=True)
        limits = job["limits"]
        self.assertEqual(limits["cap_mib"], 2560)
        self.assertEqual(limits["cpu_seconds"], 25)
        self.assertEqual(limits["file_bytes"], 32 << 20)
        self.assertGreaterEqual(limits["landlock"], 3)
        self.assertTrue(limits["seccomp"])
        denied = json.loads((path / "probe.json").read_bytes())
        for key in ("input_write", "outside_read", "outside_write", "extra_output", "link", "unlink"):
            self.assertEqual(denied[key], errno.EACCES, key)
        self.assertEqual(denied["memory"], errno.ENOMEM)
        self.assertEqual(denied["file_size"], errno.EFBIG)
        self.assertEqual(denied["exec"], errno.EPERM)
        self.assertEqual(denied["fork"], errno.EPERM)
        self.assertEqual(denied["input"]["probe"], "limits")
        self.assertFalse((path.parent / "deny").exists())

    def test_preserve_failures(self):
        path, _ = self.sample("memory")
        self.assertIn(b"Errno 12", (path / "console.log").read_bytes())
        path, job = self.sample("overflow")
        self.assertEqual(job["error"], "console output limit")
        self.assertGreater(job["console_bytes"], runner.MAX_CONSOLE)
        self.assertEqual((path / "console.log").stat().st_size, 16384)
        path, job = self.sample("partial")
        self.assertEqual(job["code"], 0)
        self.assertIn("JSONDecodeError", job["error"])
        self.assertEqual((path / "probe.json").read_bytes(), b'{"incomplete":')

    def test_audit_and_fixed_language(self):
        path, _ = self.sample("audit")
        events = json.loads((path / "access.json").read_bytes())
        self.assertIn(["unlisted", "deny", False], events)
        path, job = self.sample("routine", ok=True)
        self.assertEqual(job["files"]["language.py"], runner._sha((runner.F4 / "language.py").read_bytes()))
        self.assertEqual(json.loads((path / "probe.json").read_bytes())["rows"], [["result", ["+", 1, 2]]])
        self.assertFalse(list(path.rglob("*.pyc")))
        self.assertFalse(any(p.is_file() or p.is_symlink() for p in (path / "private").rglob("*")))
        self.assertEqual(job["outputs"]["probe.json"], runner._sha((path / "probe.json").read_bytes()))

    def test_process_shared_slot_limit(self):
        with runner._slot(), runner._slot(), patch.object(runner.time, "sleep", side_effect=BlockingIOError):
            with self.assertRaises(BlockingIOError), runner._slot():
                self.fail("unexpected third CAD slot")
        with runner._slot():
            pass

    def test_mutation_and_output_substitution(self):
        original = runner._invoke
        for kind in ("input", "output"):
            def tamper(wd, *args):
                original(wd, *args)
                if kind == "input":
                    (wd / "test.json").write_bytes(b"{}")
                else:
                    (wd / "probe.json").rename(wd / "original.json")
                    (wd / "probe.json").symlink_to("original.json")

            with patch.object(runner, "_invoke", tamper):
                key, err = runner.probe(self.root, "routine")
            self.assertIn("ValueError", err)
            job = runner._read_json(self.root / "work" / key / "job.json")
            self.assertFalse(job["access_ok"])

    def test_deadline_and_cleanup(self):
        seconds = 25 if os.environ.get("NB09_FULL_TIMEOUT_TEST") == "1" else 1
        path, job = self.sample("timeout", timeout=seconds)
        self.assertEqual(job["error"], "timeout")
        self.assertEqual(job["code"], -signal.SIGKILL)
        self.assertGreaterEqual(job["ms"], seconds * 1000 - 20)
        self.assertTrue((path / "test.json").is_file())

    def test_no_redirect_or_replace(self):
        child = self.root / "redirect"
        child.symlink_to(self.root, target_is_directory=True)
        for base in (child, self.root / ".." / "escape", runner.ROOT / "runtime"):
            with self.assertRaises(ValueError):
                runner.probe(base, "routine")
        data = self.root / "original"
        data.write_bytes(b"signed")
        link = self.root / "symlink"
        link.symlink_to(data)
        with self.assertRaises(ValueError):
            runner._read(link)
        hard = self.root / "hard"
        os.link(data, hard)
        with self.assertRaises(ValueError):
            runner._read(hard)
        with self.assertRaises(FileExistsError):
            runner._publish(data, b"replacement")
        self.assertEqual(data.read_bytes(), b"signed")

    def test_closed_interface(self):
        for timeout in (-1, 0, 26):
            with self.assertRaises(ValueError):
                runner.probe(self.root, "routine", timeout)
        for script, inputs in [
            ("other.py", {}), ("probe", {}), ("../worker.py", {}),
            ("worker.py", {"document.json": {}, "edit.json": {}, "extra.py": b"source"}),
            ("observe.py", {"expected.json": {}, "../o.brep": b"bad"}),
        ]:
            with self.assertRaises(ValueError):
                runner.job(self.root, script, inputs)
        with self.assertRaises(ValueError):
            runner.probe(self.root, "print('no')")
        with patch.dict(os.environ, {"NB09_CAD_PYTHON": str(self.root / "data")}):
            with self.assertRaises((ValueError, FileNotFoundError)):
                runner.cad_paths()

    def test_reader_inputs(self):
        worker = runner._sources("worker.py", {"document.json": {}, "edit.json": {}})
        self.assertEqual(set(worker), {"worker.py", "engine.py", "language.py"})
        for path, case in [(runner.F8 / "reader8.py", "fixedtop"), (runner.HERE / "reader9.py", "new"),
                           (runner.HERE.parent / "foundation07/sensor.py", {"d": ["bound", "o", 0]})]:
            inputs = {"o.brep": b"o", "u.brep": b"u", "expected.json": {"case": case, "p": {}}}
            reader = runner._sources("observe.py", inputs)
            self.assertEqual(set(reader), {"observe.py"})
            self.assertTrue(reader["observe.py"].endswith(path.read_bytes()))
            compile(reader["observe.py"], "observe.py", "exec")


if __name__ == "__main__":
    unittest.main()
