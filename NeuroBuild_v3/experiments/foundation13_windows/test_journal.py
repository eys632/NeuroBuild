"""No live URL, credential, model process or GPU calls."""
from contextlib import nullcontext
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import journal_win as j
import prepare_win
import reconstruct
from storage import LAB, MODEL, decode, digest, encode, folder, lock, read, safe, save
import study


class Journal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = reconstruct.packets()
        cls.seal = digest(b"synthetic reservation tests")
        cls.tmp = folder(LAB / "tmp")

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=self.tmp)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "run"

    def attempt(self, fixture):
        j.collect(self.root, self.seal, self.plan, nullcontext(fixture), mock=True)

    def test_success_replay_and_late_resubmission(self):
        self.attempt(j.Fixture())
        replies, times = j.replay(self.root, self.seal, self.plan, mock=True)
        self.assertEqual(list(replies), list(self.plan)[2:])
        self.assertEqual(len(times), 288)
        before = read(self.root / "completed.json")
        self.assertTrue(decode(before)["mock"])
        with self.assertRaises(FileExistsError):
            self.attempt(j.Fixture())
        self.assertEqual(before, read(self.root / "completed.json"))
        with self.assertRaises(ValueError):
            j.replay(self.root, self.seal, self.plan, mock=False)
        # Deliberate corruption only inside this synthetic test case.
        (self.root / "anchors/003.sha256").write_bytes(b"0" * 64)
        with self.assertRaisesRegex(ValueError, "anchor"):
            j.replay(self.root, self.seal, self.plan, mock=True)

    def test_missing_reply_is_never_retried(self):
        real = j.Fixture()
        answer_for = real.post
        keys = list(self.plan)
        calls = []

        def lose(key, body, phase):
            i = len(calls)
            self.assertEqual(read(self.root / "events" / f"{i:03}.reserve"),
                             j._reserve(digest(read(self.root / "begin.json")) if i == 0
                                        else read(self.root / "anchors" / f"{i-1:03}.sha256").decode(),
                                        i, key, body))
            calls.append(key)
            answer = answer_for(key, body, phase)
            if i == 3:
                raise TimeoutError("response lost after send")
            return answer

        with patch.object(j.Fixture, "post", side_effect=lose):
            with self.assertRaises(TimeoutError):
                self.attempt(j.Fixture())
            with self.assertRaises(FileExistsError):
                self.attempt(j.Fixture())
        self.assertEqual(calls, keys[:4])
        self.assertEqual(decode(read(self.root / "interrupted.json"))["state"], "dispatch_unknown")
        self.assertTrue((self.root / "events/002.confirmed").exists())
        self.assertFalse((self.root / "events/003.confirmed").exists())
        with self.assertRaisesRegex(ValueError, "interrupted"):
            j.replay(self.root, self.seal, self.plan, mock=True)

    def test_envelope_corruption_saved(self):
        fixture = j.Fixture()
        key = list(self.plan)[2]
        fixture.replies[key] = b'{"done":true,"done":false}'
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.attempt(fixture)
        self.assertEqual(read(self.root / "replies/002.response"), b'{"done":true,"done":false}')
        self.assertEqual(len(fixture.replies), 287)

    def test_bad_setup_prevents_main(self):
        fixture = j.Fixture()
        fixture.replies["pilot-p02"] = encode(dict(model=MODEL, mock=True, done=True, done_reason="length"))
        with self.assertRaisesRegex(ValueError, "pilot"):
            self.attempt(fixture)
        self.assertEqual(len(fixture.replies), 288)

    def test_unconfirmed_monitor_stops_journal(self):
        fixture = j.Fixture()
        with patch.object(fixture, "post", side_effect=RuntimeError("monitor gap")):
            with self.assertRaisesRegex(RuntimeError, "gap"):
                self.attempt(fixture)
        self.assertFalse((self.root / "completed.json").exists())
        self.assertEqual(decode(read(self.root / "interrupted.json"))["index"], 0)

    def test_lost_release_cannot_count_as_completed(self):
        folder(self.root / "service")
        save(self.root / "service/released.json", encode(dict(returned=False)))
        with self.assertRaisesRegex(ValueError, "release"):
            j._release(self.root, False)

    def test_card_hold_before_claim(self):
        with patch.object(study, "profile", return_value={"port": 54321}), \
             patch("device_win.Inventory") as monitor, patch("device_win.listener", return_value=None), \
             patch.object(study, "save"), patch.object(study.time, "sleep"):
            monitor.return_value.read.side_effect = [
                dict(compute={}, total_mib=24564, used_mib=800, free_mib=23000) for _ in range(3)]
            with self.assertRaisesRegex(ValueError, "no dispatch claim"):
                study.observe(admission=True)
            self.assertEqual(monitor.return_value.read.call_count, 3)

    def test_live_evidence_seal_covers_raw_monitor(self):
        out = folder(self.root / "service")
        card = dict(compute={}, used_mib=40, uuid="synthetic")
        release = dict(returned=True, monitor_ok=True, complete=True, posts=290,
                       confirmed=290, pilot_positive=4, remaining=[], listener=None, final=card,
                       samples=1, error=None, pending=None, cleanup_errors=[], monitor_error=None)
        save(out / "released.json", encode(release))
        for n in range(3):
            save(out / f"preflight-{n}.json", encode(card))
        save(out / "child.log", b"simulated")
        trace = out / "monitor.jsonl"
        save(trace, encode({"sample": 1}))
        proof = j._release(self.root, False)
        trace.write_bytes(encode({"sample": 2}))
        self.assertNotEqual(j._release(self.root, False), proof)
        trace.write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "observations"):
            j._release(self.root, False)

    def test_duplicate_body_order_and_lane(self):
        with self.assertRaises(ValueError):
            j._check(dict(reversed(self.plan.items())))
        dup = dict(self.plan)
        dup[list(dup)[-1]] = list(dup.values())[2]
        with self.assertRaises(ValueError):
            j._check(dup)
        with self.assertRaises(ValueError):
            j.collect(j.LIVE, self.seal, self.plan, None, mock=True)
        with self.assertRaises(ValueError):
            j.collect(self.root, self.seal, self.plan, None, mock=False)

    def test_exclusive_lock_and_private_paths(self):
        folder(self.root)
        with lock(self.root / "gpu.lock"):
            with self.assertRaises(OSError), lock(self.root / "gpu.lock"):
                self.fail("duplicate lock")
        with lock(self.root / "gpu.lock"):
            pass
        for path in [LAB.parent, LAB / "../other", LAB / "tmp:other"]:
            with self.assertRaises(ValueError):
                safe(path)

    def test_static_metadata_cannot_authorize_session(self):
        with self.assertRaises(ValueError):
            study.authorization(None, {}, self.seal)
        with self.assertRaises(ValueError):
            prepare_win.selected(b'{"runner":"llamacpp"}')
        with self.assertRaises(ValueError):
            prepare_win.blob({"digest": "../other", "size": 3})


if __name__ == "__main__":
    unittest.main()
