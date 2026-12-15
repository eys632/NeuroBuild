"""Synthetic tests only. For file cases set TMPDIR to the private study run's tmp directory."""
from hashlib import sha256
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ledger10 import Ledger, TMP_ROOT


def fingerprint(label):
    return sha256(("synthetic:" + label).encode()).hexdigest()


TMP = Path(os.environ.get("TMPDIR", ".")).absolute()
FREEZE = fingerprint("protocol")
PLAN = [(label, fingerprint(label)) for label in ("first", "second", "third")]
RECEIPT = fingerprint("receipt")


class Contract(unittest.TestCase):
    def test_constraints(self):
        for plan in ([], PLAN + [PLAN[0]], PLAN + [("other", PLAN[0][1])],
                     PLAN + [("first", RECEIPT)], [("../escape", RECEIPT)], [("key", "x" * 64)]):
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                Ledger(TMP, FREEZE, plan)
        with self.assertRaises(ValueError):
            Ledger(TMP, "invalid", PLAN)
        with self.assertRaises(ValueError):
            Ledger(TMP, FREEZE, PLAN, create=True, expected_head=RECEIPT)

    def test_state_order(self):
        model = Ledger(TMP, FREEZE, PLAN)
        with self.assertRaises(ValueError):
            model._transition("reserve", *PLAN[1])
        model._transition("reserve", *PLAN[0])
        with self.assertRaises(ValueError):
            model._transition("receipt", "second", RECEIPT)
        model._transition("receipt", "first", RECEIPT)
        with self.assertRaises(ValueError):
            model._transition("receipt", "first", RECEIPT)
        model._transition("reserve", *PLAN[1])
        self.assertEqual(model._spent, dict(first="received", second="uncertain"))

    def test_outside_scratch_refused(self):
        with self.assertRaises(ValueError), Ledger(TMP_ROOT, FREEZE, PLAN, create=True):
            self.fail("unsafe location accepted")


@unittest.skipUnless(TMP.name == "tmp" and TMP.parent.parent == TMP_ROOT, "set private study TMPDIR")
class Journal(unittest.TestCase):
    def setUp(self):
        self.assertEqual(TMP.resolve(strict=True), TMP)
        folder = tempfile.TemporaryDirectory(dir=TMP, prefix="mock-ledger-")
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)

    def session(self, **kwargs):
        return Ledger(self.path, FREEZE, PLAN, **kwargs)

    def test_exclusive_lock_order_and_exhaustion(self):
        with self.session(create=True) as book:
            with self.assertRaises(BlockingIOError), self.session():
                self.fail("concurrent access")
            for args in [PLAN[1], ("first", RECEIPT), ("first", "raw")]:
                with self.assertRaises(ValueError):
                    book.reserve(*args)
            for key, request in PLAN:
                book.reserve(key, request)
                with self.assertRaises(ValueError):
                    book.reserve(key, request)
                book.finish(key, RECEIPT)
                with self.assertRaises(ValueError):
                    book.finish(key, RECEIPT)
            with self.assertRaises(ValueError):
                book.reserve(*PLAN[0])
            head = book.head
        with self.assertRaises(ValueError):
            book.finish("third", RECEIPT)
        with self.session(expected_head=head) as reopened:
            self.assertEqual(list(reopened.states.values()), ["received"] * 3)
            self.assertEqual(head, reopened.head)

    def test_disconnect_consumes_exactly_one(self):
        with self.assertRaises(InterruptedError), self.session(create=True) as book:
            book.reserve(*PLAN[0])
            raise InterruptedError("synthetic interruption")
        with self.session() as resumed:
            self.assertEqual(resumed.states["first"], "uncertain")
            with self.assertRaises(ValueError):
                resumed.finish("first", RECEIPT)
            with self.assertRaises(ValueError):
                resumed.reserve(*PLAN[0])
            resumed.reserve(*PLAN[1])
            resumed.finish("second", RECEIPT)
        with self.session() as again:
            self.assertEqual(again.states, dict(first="uncertain", second="received", third="pending"))
            again.reserve(*PLAN[2])
        with self.session() as final:
            self.assertEqual(final.states["third"], "uncertain")
            with self.assertRaises(ValueError):
                final.reserve(*PLAN[2])

    def test_frozen_plan_binding(self):
        with self.session(create=True):
            pass
        for freeze, plan in [(fingerprint("changed"), PLAN), (FREEZE, PLAN[::-1]),
                             (FREEZE, [("first", RECEIPT), *PLAN[1:]])]:
            with self.assertRaises(ValueError), Ledger(self.path, freeze, plan):
                self.fail("changed plan accepted")
        with self.assertRaises(ValueError), self.session(create=True):
            self.fail("existing records reinitialized")

    def test_modified_and_truncated_journal(self):
        journal = self.path / "events"
        with self.session(create=True) as book:
            original = journal.read_bytes()
            book.reserve(*PLAN[0])
            book.finish("first", RECEIPT)
            full = journal.read_bytes()
            journal.write_bytes(full.replace(RECEIPT.encode(), fingerprint("changed").encode()))
            with self.assertRaises(ValueError):
                book.reserve(*PLAN[1])
        for data in (journal.read_bytes(), original, full[:-1], full + b"\n"):
            journal.write_bytes(data)
            with self.assertRaises(ValueError), self.session():
                self.fail("journal corruption accepted")

    def test_external_anchor_rejects_coordinated_rollback(self):
        with self.session(create=True) as book:
            old = {p: p.read_bytes() for p in self.path.iterdir()}
            book.reserve(*PLAN[0])
            anchor = book.head
        for path, data in old.items():
            path.write_bytes(data)
        with self.assertRaises(ValueError), self.session(expected_head=anchor):
            self.fail("restored old files accepted")

    def test_interrupted_commit_is_not_resumable(self):
        with self.session(create=True) as book:
            with patch("ledger10.os.fsync", side_effect=OSError("interrupted log flush")):
                with self.assertRaises(OSError):
                    book.reserve(*PLAN[0])
            with self.assertRaises(ValueError):
                book.finish("first", RECEIPT)
            with self.assertRaises(ValueError):
                _ = book.head
        with self.assertRaises(ValueError), self.session():
            self.fail("torn write was treated as fresh")

    def test_linked_or_missing_records(self):
        with self.session(create=True):
            pass
        chain = self.path / "chain"
        chain.unlink()
        with self.assertRaises(ValueError), self.session():
            self.fail("lost chain")
        chain.symlink_to("events")
        with self.assertRaises(OSError), self.session():
            self.fail("redirected file")


if __name__ == "__main__":
    unittest.main()
