"""No Ollama, GPU, live packets, drivers or network are required by these tests."""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import device_win as device
import service_win as service
from storage import LAB, MODEL, PIN, decode, digest, encode, folder, save


def sample(**kwargs):
    return dict(dict(driver="mock", uuid="synthetic", total_mib=24564, used_mib=500,
                     free_mib=24064, compute={}, util=0), **kwargs)


class WindowsChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=folder(LAB / "device-tests"))
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.cfg = dict(memory_validated=True, gpu_uuid="synthetic", port=54321,
                        models=self.base / "store", driver="mock")

    def test_job_tracks_only_private_python(self):
        # Exercise real suspended assignment, handle pins, creation times, child
        # containment and release using a sleeping stdlib process, never Ollama.
        job = device.Job()
        self.addCleanup(job.close)
        env = service.environment(self.base, self.cfg)
        child = Path(sys._base_executable).resolve()
        code = ("import subprocess,sys,time; "
                "p=subprocess.Popen([sys.executable,'-I','-B','-c','import time;time.sleep(15)']); "
                "time.sleep(15)")
        job.spawn([str(child), "-I", "-B", "-c", code], child, env, self.base, self.base/"test.log")
        until = time.monotonic() + 4
        owners = job.family()
        while len([p for p in owners.values() if p["exe"] == child.name]) != 2 and time.monotonic() < until:
            time.sleep(.05)
            owners = job.family()
        self.assertEqual(len([p for p in owners.values() if p["exe"] == child.name]), 2)
        self.assertIn(job.pid, owners)
        self.assertNotIn(os.getpid(), owners)
        self.assertGreater(owners[job.pid]["creation"], 0)
        self.assertEqual(owners, job.family())
        job.stop()
        self.assertFalse(job.pids())
        with self.assertRaises(device.Stop):
            job.family()

    def test_environment_rejects_parent_options(self):
        with patch.dict(os.environ, CUDA_VISIBLE_DEVICES="other", OLLAMA_VULKAN="1",
                        HTTPS_PROXY="untrusted"):
            env = service.environment(self.base, self.cfg)
        self.assertEqual(env["CUDA_VISIBLE_DEVICES"], self.cfg["gpu_uuid"])
        self.assertEqual(env["OLLAMA_HOST"], "127.0.0.1:54321")
        self.assertEqual(env["OLLAMA_VULKAN"], "0")
        self.assertEqual(env["OLLAMA_NOPRUNE"], "1")
        self.assertNotIn("HTTPS_PROXY", env)
        for field in ("USERPROFILE", "TEMP", "CUDA_CACHE_PATH", "VK_DRIVER_FILES"):
            self.assertTrue(Path(env[field]).is_relative_to(self.base))

    def test_no_start_without_memory_validation(self):
        self.cfg["memory_validated"] = False
        with patch.object(service, "Inventory") as monitor, patch.object(service, "Job") as job:
            with self.assertRaises(device.Stop):
                with service.Service(self.cfg, self.base):
                    self.fail()
            monitor.assert_not_called()
            job.assert_not_called()

    def test_preflight(self):
        service.preflight(self.cfg, sample(), None)
        for cfg, card, port in [
            (self.cfg, sample(used_mib=565), None),
            (self.cfg, sample(), 123),
            (self.cfg, sample(compute={100: None}), None),
            (self.cfg, sample(uuid="different"), None),
            (self.cfg, sample(driver="different"), None),
            (dict(self.cfg, memory_validated=False), sample(), None),
        ]:
            with self.assertRaises(device.Stop):
                service.preflight(cfg, card, port)

    def test_cuda_launch_log(self):
        log = ('msg="inference compute" library=CUDA filter_id=synthetic \n'
               'default context\nusing device CUDA0\noffloaded 65/65 layers to GPU\n'
               'POST "/api/chat"\n')
        service.backend(log, "synthetic", True, 1)
        for issue in [log.replace("65/65", "64/65"), log+"library=Vulkan",
                      log+"using device Vulkan", log+'POST "/api/chat"',
                      log.replace("synthetic", "other"), log+log]:
            with self.assertRaises(device.Stop):
                service.backend(issue, "synthetic", True, 1)

    def test_wddm_unknown_not_positive(self):
        row = dict(pid=7, creation=123)
        item = dict(name=MODEL, digest=PIN, details={"quantization_level": "Q4_K_M"},
                    context_length=16384, size_vram=10000)
        card = sample(compute={7: None})
        self.assertIsNone(service.resident([item], card, {7: row}, row, 25))
        for field in (dict(digest="wrong"), dict(context_length=100), dict(size_vram=0),
                      dict(details={"quantization_level":"Q8"})):
            with self.assertRaises(device.Stop):
                service.resident([dict(item, **field)], card, {7:row}, row, 25)
        for bad, owners in [(card, {7:dict(row, creation=456)}),
                            (sample(compute={7:0}), {7:row}),
                            (sample(compute={7:None, 9:None}), {7:row}),
                            (sample(used_mib=25, compute={7:None}), {7:row})]:
            with self.assertRaises(device.Stop):
                service.resident([item], bad, owners, row, 25)

    def test_monitoring_gap_and_pilot_boundaries(self):
        sec = service.NS
        a = dict(start=0, nvml_start=10, nvml_end=20, end=30)
        service.check_gap(None, a)
        service.check_gap(a, {key:value+sec for key,value in a.items()})
        with self.assertRaises(device.Stop):
            service.check_gap(a, {key:value+sec+1 for key,value in a.items()})
        runner = dict(pid=7)
        clock = dict(start=4*sec, sent=5*sec, headers=6*sec, end=7*sec)
        rows = [dict(start=t, end=t+2, runner=runner, card=sample(util=3))
                for t in [1, 5*sec+1, 12*sec]]
        self.assertEqual(service.pilot_proof(rows, clock, runner), 1)
        for start, util in [(clock["sent"], 5), (clock["headers"]-2, 5), (5*sec+1, 0)]:
            rows[1].update(start=start, end=start+2, card=sample(util=util))
            with self.assertRaises(device.Stop):
                service.pilot_proof(rows, clock, runner)

    def test_monitor_error_interrupts_and_records(self):
        live = service.Service(self.cfg, self.base)
        folder(live.out)
        live.job, live.inv, live.trace = Mock(), Mock(), Mock()
        live.job.pids.return_value = []
        live.job.known = {}
        live.initial = sample()
        live.inv.read.side_effect = [device.Stop("NVML query failed"), sample()]
        live.active = Mock()
        live._watch()
        live.active.shutdown.assert_called_once()
        with patch.object(service, "listener", return_value=None), self.assertRaises(device.Stop):
            live.__exit__(None, None, None)
        state = decode((live.out / "released.json").read_bytes())
        self.assertEqual(state["monitor_error"], "NVML query failed")
        self.assertFalse(state["monitor_ok"] or state["complete"])

    def test_unresolved_release_is_not_completion(self):
        live = service.Service(self.cfg, self.base)
        folder(live.out)
        live.job, live.inv = Mock(), Mock()
        live.rows = [{}]
        live.confirmed = live.posts = service.POSTS
        live.positive = 2
        live.job.pids.return_value = []
        live.job.known = {}
        live.inv.read.side_effect = device.Stop("return query failed")
        with self.assertRaises(device.Stop):
            live.__exit__(None, None, None)
        state = decode((live.out / "released.json").read_bytes())
        self.assertFalse(state["returned"] or state["complete"])
        self.assertIn("return query failed", state["cleanup_errors"])

    def test_reservation_and_previous_confirmation_are_bound(self):
        live = service.Service(self.cfg, self.base)
        live.begin = b"synthetic"
        save(self.base / "begin.json", live.begin)
        events = folder(self.base / "events")
        digest0 = save(events / "000.reserve", encode(dict(n=0, previous=digest(live.begin),
                       phase="load", key="one", request=digest(b"one"))))
        live._reserve("one", b"one", "load")
        with self.assertRaises(device.Stop):
            live._reserve("one", b"other", "load")
        previous = save(events / "000.confirmed", encode(dict(reservation=digest0)))
        with self.assertRaises(device.Stop):
            live._reserve("one", b"one", "load")
        live.confirmed = 1
        save(folder(self.base / "anchors") / "000.sha256", previous.encode())
        save(events / "001.reserve", encode(dict(n=1, previous=previous, phase="pilot",
                                                 key="two", request=digest(b"two"))))
        live._reserve("two", b"two", "pilot")
        save(self.base / "interrupted.json", b"{}")
        with self.assertRaises(device.Stop):
            live._reserve("two", b"two", "pilot")

    def test_after_failure_preserves_receipt_and_blocks_new_attempt(self):
        live = service.Service(self.cfg, self.base)
        folder(live.out)
        live.open = True
        live._reserve = Mock()
        live.plan = (("test", b"request"),)
        live._evidence = Mock(return_value=dict(posts=0, sample=dict(card=sample())))
        wrong = encode(dict(model="other", done=True))
        live._http = Mock(side_effect=[dict(models=[]), wrong])
        with self.assertRaises(device.Stop):
            live.post("test", b"changed", "load")
        live._http.assert_not_called()
        for _ in range(2):
            with self.assertRaises(device.Stop):
                live.post("test", b"request", "load")
        self.assertEqual(live._http.call_count, 2)  # one ps and one chat only
        self.assertEqual((live.out / "000.response").read_bytes(), wrong)
        self.assertEqual(live.confirmed, 0)
        self.assertEqual(live.posts, 1)


if __name__ == "__main__":
    unittest.main()
