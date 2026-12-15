"""Synthetic clocks and dicts only. No sockets, system probes, subprocesses or files."""
import json
from pathlib import Path
from unittest import TestCase, mock, main

import guard10 as guard

S = guard.NS
STEP = S // 5
START = 3*S
SENT = START + STEP//2
HEADERS = 5*S - STEP//2
END = 5*S
RUNNER = dict(pid=51, parent=43, start_ticks=40, exe="synthetic")
KEY = next(iter(guard.SLOTS))


def clocks():
    result = []
    for i in range(51):
        t = i*STEP
        loaded = i >= 19
        result.append(dict(start_ns=t, device_start_ns=t, device_ns=t, at_ns=t,
                           loaded=loaded, runner=RUNNER if loaded else None,
                           util=25 if i == 22 else 0))
    return result


def proof(rows, start=START, end=END):
    return guard.evidence(rows, start, SENT, HEADERS, end, RUNNER)


def inventory():
    return {k: dict(mib=16, util=0, graphics=[9], compute={}) for k in ("a", "b")}


class ClockChecks(TestCase):
    def test_exact_window_boundaries(self):
        p = proof(clocks())
        self.assertEqual((p["before_ns"], p["after_ns"], p["positive"]), (3*S, 5*S, 1))
        self.assertEqual(set(p["max_gap_ns"].values()), {STEP})
        self.assertEqual(p["witness"]["runner"], RUNNER)

    def test_one_nanosecond_short(self):
        with self.assertRaisesRegex(RuntimeError, "pre-window"):
            proof(clocks(), start=START-1)
        with self.assertRaisesRegex(RuntimeError, "post-window"):
            proof(clocks(), end=END+1)

    def test_loading_and_post_response_peak_do_not_count(self):
        rows = clocks()
        rows[22]["util"] = 0
        rows[18]["util"] = 99
        rows[25].update(util=95, start_ns=END+79_000_000, device_start_ns=END+79_000_000,
                        device_ns=END+79_000_000, at_ns=END+79_000_000)
        with self.assertRaisesRegex(RuntimeError, "simultaneous"):
            proof(rows)

    def test_a_sample_straddling_response_is_not_in_flight(self):
        rows = clocks()
        rows[22]["util"] = 0
        rows[24].update(util=90, at_ns=HEADERS)
        with self.assertRaisesRegex(RuntimeError, "simultaneous"):
            proof(rows)

    def test_lost_child_or_changed_start_tick(self):
        for runner in (None, dict(RUNNER, start_ticks=41), dict(RUNNER, parent=9)):
            rows = clocks()
            rows[22]["runner"] = runner
            with self.assertRaisesRegex(RuntimeError, "child"):
                proof(rows)

    def test_disappearing_resident_invalidates_earlier_peak(self):
        for i in (23, 29):
            rows = clocks()
            rows[i].update(loaded=False, runner=None)
            with self.assertRaisesRegex(RuntimeError, "disappeared"):
                proof(rows)

    def test_missing_sample_windows(self):
        for i in (1, 16, 33):
            rows = clocks()
            del rows[i:i+5]
            with self.assertRaisesRegex(RuntimeError, "gap"):
                proof(rows)
        rows = clocks()
        del rows[3:7]  # exactly one second
        self.assertEqual(proof(rows)["max_gap_ns"]["before"], S)
        rows[3]["at_ns"] += 1
        with self.assertRaisesRegex(RuntimeError, "gap"):
            proof(rows)

    def test_device_gap_with_contiguous_outer_timestamps(self):
        rows = clocks()
        del rows[3:7]
        rows[2].update(start_ns=2*STEP-1, device_start_ns=2*STEP-1, device_ns=2*STEP-1)
        rows[1].update(start_ns=STEP-1, device_start_ns=STEP-1, device_ns=STEP-1)
        rows[3]["start_ns"] -= 1
        with self.assertRaisesRegex(RuntimeError, "gap"):
            proof(rows)

    def test_stopped_monitor(self):
        live = guard.Live(None, allowed=lambda: True, progress=lambda *x: None)
        with self.assertRaisesRegex(RuntimeError, "inactive"):
            live._health()
        live.failure = ValueError()
        with self.assertRaisesRegex(RuntimeError, "monitor stopped"):
            live._health()


class IdentityChecks(TestCase):
    def test_snapshot_fixture_requires_complete_counters(self):
        raw = ("<root><gpu><uuid>a</uuid><fb_memory_usage><used>80 MiB</used></fb_memory_usage>"
               "<utilization><gpu_util>5 %</gpu_util></utilization><processes>"
               "<process_info><pid>51</pid><type>C</type><used_memory>50 MiB</used_memory>"
               "</process_info></processes></gpu></root>")
        self.assertEqual(guard.parse_devices(raw)["a"],
                         dict(mib=80, util=5, graphics=[], compute={51: 50}))
        for field in ("5 %", "50 MiB", "80 MiB"):
            with self.assertRaises(RuntimeError):
                guard.parse_devices(raw.replace(field, "N/A"))

    def test_return_requires_free_port_pids_and_both_devices(self):
        self.assertTrue(guard.returned_to_baseline(inventory(), inventory(), None, []))
        self.assertFalse(guard.returned_to_baseline(inventory(), inventory(), 43, []))
        self.assertFalse(guard.returned_to_baseline(inventory(), inventory(), None, [51]))
        for name in ("a", "b"):
            current = inventory()
            current[name]["mib"] += 1
            self.assertFalse(guard.returned_to_baseline(current, inventory(), None, []))

    def test_contamination(self):
        guard.check_devices(inventory(), "a")
        for change in ({"compute": {7: 42}}, {"graphics": [9, 8]}, {"mib": 25}, {"util": -1}):
            gpu = inventory()
            gpu["b"].update(change)
            with self.assertRaises(RuntimeError):
                guard.check_devices(gpu, "a", inventory())

    def test_missing_assignment_or_preexisting_compute(self):
        gpu = inventory()
        with self.assertRaises(RuntimeError):
            guard.check_devices(gpu, "absent")
        gpu["a"]["compute"] = {88: 20}
        with self.assertRaises(RuntimeError):
            guard.check_devices(gpu, "a")

    def test_single_cuda_discovery_and_complete_offload(self):
        info = 'msg="inference compute" library=CUDA filter_id=a only\n'
        log = info + "default context\nusing device CUDA0\noffloaded 65/65 layers to GPU\n"
        self.assertEqual(guard.discovery(log, "a", True), info.strip())
        for bad in (info+log, log.replace("CUDA0", "Vulkan"), log.replace("65/65", "64/65"),
                    log.replace("filter_id=a", "filter_id=b"), log.replace("CUDA ", "CPU ")):
            with self.assertRaises(RuntimeError):
                guard.discovery(bad, "a", True)

    def test_context_and_model_identity(self):
        model = dict(name=guard.MODEL, digest=guard.DIGEST, context_length=16384,
                     size_vram=8, details=dict(quantization_level="Q4_K_M"))
        guard.model_ok(model)
        for change in (dict(context_length=4096), dict(size_vram=0), dict(name="other"),
                       dict(digest=guard.DIGEST[:8]), dict(details=dict(quantization_level="other"))):
            with self.assertRaises(RuntimeError):
                guard.model_ok(dict(model, **change))


class Virtual(guard.Live):
    """Exercise journal callbacks with deterministic data and no live implementation."""
    def __init__(self, resumed=False):
        super().__init__(Path("fiction"), allowed=lambda: True, progress=lambda *x: None)
        self.open, self.uid, self.rows = True, "a", clocks()
        self.pilot_sha256 = "old" if resumed else None
        self.runner = RUNNER if resumed else None
        self.observed = []
        self.answer = guard.encode(dict(model=guard.MODEL, done=True, done_reason="stop", eval_count=100,
                                        message=dict(role="assistant", content="synthetic")))

    def _check(self, loaded):
        self.observed.append(("check", loaded))
        return dict(sample=dict(runner=RUNNER if loaded else None))

    def _health(self):
        pass

    def _wait(self, deadline_ns):
        self.observed.append(("wait", deadline_ns))

    def _http(self, endpoint, body):
        self.observed.append(("exchange", endpoint))
        self.window = dict(start=START, sent=SENT, headers=HEADERS, end=END)
        return self.answer


def synthetic():
    return guard.packet([dict(role="system", content="fixture"), dict(role="user", content="x")],
                        guard.SLOTS[KEY])


class SequenceChecks(TestCase):
    def setUp(self):
        patch = mock.patch.object(guard, "_save", side_effect=lambda _, obj: guard.sha(guard.encode(obj)))
        self.addCleanup(patch.stop)
        self.save = patch.start()

    def test_pilot_packet(self):
        raw = guard.pilot_bytes()
        self.assertTrue(guard.request_ok("pilot", raw))
        self.assertFalse(guard.request_ok("pilot", synthetic()))
        data = json.loads(synthetic())
        data["stream"] = True
        self.assertFalse(guard.request_ok(KEY, guard.encode(data)))
        self.assertFalse(guard.request_ok("unknown", synthetic()))

    def test_order_and_single_generation(self):
        live = Virtual()
        with self.assertRaises(RuntimeError):
            live.guard(KEY, "before")
        live.guard("pilot", "before")
        self.assertEqual(live.transport("pilot", guard.pilot_bytes()), live.answer)
        self.assertFalse(live.ready)
        with self.assertRaises(RuntimeError):
            live.transport("pilot", guard.pilot_bytes())
        live.guard("pilot", "after")
        self.assertTrue(live.ready)
        self.assertEqual(live.observed, [("check", False), ("exchange", "chat"),
                                        ("wait", END+5*S), ("check", True)])
        live.guard(KEY, "before")
        live.transport(KEY, synthetic())
        live.guard(KEY, "after")
        self.assertEqual(live.observed[-3:], [("check", True), ("exchange", "chat"), ("check", True)])
        with self.assertRaises(RuntimeError):
            live.guard(KEY, "before")

    def test_response_available_before_after_guard_failure(self):
        live = Virtual()
        live.rows[22]["util"] = 0
        live.guard("pilot", "before")
        self.assertEqual(live.transport("pilot", guard.pilot_bytes()), live.answer)
        with self.assertRaisesRegex(RuntimeError, "simultaneous"):
            live.guard("pilot", "after")
        self.assertFalse(live.ready)
        for key in (KEY, "pilot"):
            with self.assertRaises(RuntimeError):
                live.guard(key, "before")

    def test_first_resumed_generation_still_needs_proof(self):
        live = Virtual(resumed=True)
        with self.assertRaises(RuntimeError):
            live.guard("pilot", "before")
        live.rows[22]["util"] = 0
        live.guard(KEY, "before")
        live.transport(KEY, synthetic())
        with self.assertRaises(RuntimeError):
            live.guard(KEY, "after")

    def test_reload_has_no_message_and_must_not_generate(self):
        live = Virtual(resumed=True)
        def fake(endpoint, body):
            self.assertEqual(endpoint, "chat")
            self.assertEqual(json.loads(body)["messages"], [])
            return live.answer
        live._http = fake
        with self.assertRaisesRegex(RuntimeError, "reload"):
            live._reload()
        live.answer = guard.encode(dict(model=guard.MODEL, done=True, done_reason="load"))
        live._reload()
        self.assertFalse(live.ready)
        self.assertEqual(live.runner, RUNNER)

    def test_no_chat_without_preflight_or_explicit_authorization(self):
        live = Virtual()
        with self.assertRaises(RuntimeError):
            live.transport("pilot", guard.pilot_bytes())
        live.allowed = lambda: False
        with self.assertRaises(RuntimeError):
            live.__enter__()
        self.assertFalse(live.observed)


if __name__ == "__main__":
    main()
