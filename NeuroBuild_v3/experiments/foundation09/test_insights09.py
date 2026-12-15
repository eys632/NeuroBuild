"""Synthetic diagnostic accounting only."""
import unittest

from insights09 import paired,paths,funnel
from test_summary09 import assignments


class CompanionTests(unittest.TestCase):
    def test_designs_are_not_symbols(self):
        observations = [dict(key="one",use="solid",effect="changed"),
                        dict(key="one",use="unused",effect="unchanged"),
                        dict(key="two",use="unreached",effect="unreached"),
                        dict(key="three",use="comparison",effect="uninterpretable")]
        counts = paths(observations)
        self.assertEqual((counts['symbols'],counts['readable'],counts['designs']),(4,3,2))
        self.assertEqual((counts['any_solid'],counts['all_solid'],counts['any_effect']),(1,0,1))
        self.assertEqual((counts['comparison'],counts['unreached'],counts['unused']),(1,1,1))

    def test_same_seed_only(self):
        rows = assignments(['slot-101-Aa','slot-202-Ab','slot-303-Ba','slot-303-Bb'])
        marked = list(paired(rows))
        self.assertEqual(len(marked),36)
        self.assertEqual(sum(r['A'] for r in marked),0)
        self.assertEqual(sum(r['B'] for r in marked),1)
        with self.assertRaises(ValueError):
            list(paired(rows[:-1]))

    def test_physical_creation_is_separate(self):
        rows = [dict(cad=True,initial=False,valid=False,success=False,proof='ok'),
                dict(cad=False,initial=False,valid=False,success=False)]
        self.assertEqual(funnel(rows),dict(assigned=2,compiled=1,first_saved=1,initial=0,valid=0,final=0))


if __name__=='__main__':
    unittest.main()
