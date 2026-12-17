"""Synthetic PDH intervals only. No DLL loads or GPU access in these tests."""
import unittest
from unittest.mock import Mock

if __package__:
    from . import engine
else:
    import engine


_LUID = (0, 7)


def _row(*, pid=1, luid=_LUID, phys=0, node=0, kind="3D", status=0, busy=2, tick=100):
    return (f"pid_{pid}_luid_0x{luid[0]:08x}_0x{luid[1]:08x}"
            f"_phys_{phys}_eng_{node}_engtype_{kind}", status, busy, tick)


def _fake(first, *rest):
    counters = object.__new__(engine.Counters)
    counters._query = object()
    counters._last = engine._snapshot(first, _LUID)
    counters._capture = Mock(side_effect=[engine._snapshot(rows, _LUID) for rows in rest])
    counters._close = Mock(return_value=0)
    return counters


class EngineTests(unittest.TestCase):
    def test_per_pid_nonzero_only_and_no_adapter_merging(self):
        before = [_row(), _row(pid=2), _row(luid=(1, 7)), _row(pid=3)]
        after = [_row(busy=10, tick=200), _row(pid=2, busy=3, tick=200, status=1),
                 _row(luid=(1, 7), busy=50, tick=200), _row(pid=3, tick=200)]
        query = _fake(before, after)
        self.assertEqual(query.sample(), {1: {"3D": 8.}, 2: {"3D": 1.}})
        self.assertEqual(query.pids, {1, 2, 3})
        self.assertAlmostEqual(query.interval_s, 0.00001)

    def test_parallel_queues_and_compute_not_lost(self):
        kinds = ("Copy", "Copy", "Compute_1", "Cuda", "3D")
        before = [_row(node=n, kind=k, busy=0) for n, k in enumerate(kinds)]
        after = [_row(node=n, kind=k, busy=x, tick=200)
                 for n, (k, x) in enumerate(zip(kinds, (60, 70, 4, 1, 0)))]
        self.assertEqual(_fake(before, after).sample(),
                         {1: {"Copy": 130., "Compute_1": 4., "Cuda": 1.}})

    def test_new_and_gone_are_not_charged_for_lifetime_or_absence(self):
        query = _fake([_row()], [_row(pid=2, busy=900, tick=200)],
                      [_row(pid=2, busy=905, tick=300)])
        self.assertEqual(query.sample(), {})
        self.assertEqual((query.departed, query.pending), ({1}, {2}))
        self.assertEqual(query.sample(), {2: {"3D": 5.}})
        self.assertEqual((query.departed, query.pending), (set(), set()))

    def test_missing_selected_adapter_bad_name_status_duplicate_and_clock(self):
        for rows in ([], [_row(luid=(0, 8))], [("", 0, 0, 123)],
                     [_row(status=2)], [_row(busy=-1)], [_row(), _row()],
                     [_row(tick=0)], [_row(), _row(pid=2, tick=101)]):
            with self.subTest(rows=rows), self.assertRaises(RuntimeError):
                engine._snapshot(rows, _LUID)

    def test_timer_stall_reversal_and_counter_reset_are_not_idle(self):
        for row in (_row(), _row(tick=40), _row(busy=1, tick=200)):
            with self.subTest(row=row), self.assertRaises(RuntimeError):
                _fake([_row()], [row]).sample()

    def test_idle_and_closed_query_differ(self):
        query = _fake([_row()], [_row(tick=200)])
        self.assertEqual(query.sample(), {})
        query.close()
        query.close()
        query._close.assert_called_once()
        with self.assertRaises(RuntimeError):
            query.sample()


if __name__ == "__main__":
    unittest.main()
