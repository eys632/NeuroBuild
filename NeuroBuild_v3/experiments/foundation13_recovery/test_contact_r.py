"""Synthetic submissions to exercise the offline endpoint audit."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_r
from contact_r import check_geometry
from controls13 import normal
from grade13 import grade
from schedule13 import schedule
from truth13 import specs, table


class Contact(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = dict(truth=table(), specs=specs())
        cls.rows = []
        for slot in schedule():
            f, i, a = (slot[k] for k in ('family', 'intent', 'arm'))
            text = json.dumps(normal(f, i, a))
            if slot['key'] == 'f1-a-101-A':
                text = json.dumps(normal(f, i, 'D'))  # one rejected joint
            elif slot['key'] == 'f10-a-101-B':
                text = '{"base":"frame.min","align":"min","offset":800}'  # only correct at start
            elif slot['key'] == 'f1-a-202-C':
                text = '{"base":"frame.min","align":"min","offset":"U+180+0/(414-U)"}'
            target = cls.bundle['truth'][str(f)][i]
            cls.rows.append(dict(**slot, original=grade(text, a, slot['axis'], target),
                                 expanded=grade(text, 'D', slot['axis'], target)))

    def test_prefix_and_joined_support(self):
        out = check_geometry(self.bundle, self.rows[:95])
        for mode, wins in [('original', 93), ('expanded', 94)]:
            r = out[mode]
            self.assertEqual((r['states'], r['submissions'], r['successful']), (1615, 95, wins))
            self.assertEqual((r['common_n'], r['common_pair_n']), (23, 11))
            self.assertEqual((r['arms']['D']['pair_n'], r['arms']['D']['n']), (11, 23))
            self.assertEqual(r['arms']['B']['pairs'], 11)
            self.assertEqual(r['arms']['B']['common_pairs'], 10)
        self.assertEqual(out['original']['measured'], 1615-17)
        self.assertEqual(out['expanded']['measured'], 1615)
        self.assertEqual(out['original']['arms']['A']['common_pairs'], 10)
        self.assertEqual(out['expanded']['arms']['A']['common_pairs'], 11)
        joined = check_geometry(self.bundle, self.rows)
        for mode, wins in [('original', 285), ('expanded', 286)]:
            r = joined[mode]
            self.assertEqual((r['states'], r['successful']), (4896, wins))
            self.assertEqual((r['common_n'], r['common_pair_n']), (72, 36))
            self.assertEqual(r['arms']['C']['pairs'], 35)
            self.assertEqual(r['arms']['D']['common_pairs'], 36)
        self.assertEqual(joined['expanded']['measured'], 4895)

    def test_bad_coverage_and_changed_flags(self):
        for group in (self.rows[:94], self.rows[:96], self.rows[95:],
                      self.rows[1:96], [self.rows[1], *self.rows[1:95]]):
            with self.assertRaises(ValueError):
                check_geometry(self.bundle, group)
        prefix = deepcopy(self.rows[:95])
        r = prefix[0]['original']
        home = r['states']['home']
        for obj, key in [(r, 'final'), (r, 'available'), (r, 'initial'), (r, 'first'),
                         *[(home, k) for k in ('ok', 'lo_ok', 'hi_ok', 'size_ok')]]:
            old = obj[key]
            obj[key] = not old
            with self.assertRaises(ValueError):
                check_geometry(self.bundle, prefix)
            obj[key] = old
        del r['states']['home']
        with self.assertRaises(ValueError):
            check_geometry(self.bundle, prefix)

    def test_each_end_tolerance_and_contact(self):
        prefix = deepcopy(self.rows[:95])
        test = next(r for r in prefix if r['key'] == 'f3-a-101-D')
        cell = test['expanded']['states']['UV']
        for key in ('lo', 'hi'):
            old = cell[key]
            cell[key] = old + 0.9e-9
            check_geometry(self.bundle, prefix)
            for bad in (old + 1.1e-9, None, True, float('nan'), float('inf')):
                cell[key] = bad
                with self.assertRaises(ValueError):
                    check_geometry(self.bundle, prefix)
            cell[key] = old
        wrong = deepcopy(self.bundle)
        wrong['specs']['3']['a']['align'] = 'min'
        with self.assertRaisesRegex(ValueError, 'requested distance'):
            check_geometry(wrong, prefix)


if __name__ == '__main__':
    unittest.main()
