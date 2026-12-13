"""Local regression tests. No VM or model dependency."""
from unittest import TestCase
from . import forensic as f


class ForensicTests(TestCase):
    def test_sensitivity_does_not_change_observations(self):
        base=dict(key='k',action='finish',outcome='met',candidate='j',mesh='m',violations=[],warnings=[])
        role=sorted(f.ROLES)[0]
        summary=f.SUMMARY+'0.7m'
        rows=[dict(base,call=i,warnings=w) for i,w in enumerate(
            [[],[role],[summary],[role,summary],[role,'other'],[summary,'other']])]
        rows+=[dict(base,call=7,violations=['block']),dict(base,call=8,action='repair'),
               dict(base,call=9,candidate='k',outcome='miss')]
        saved=f.signature(rows)
        results=f.sensitivity(rows)
        self.assertEqual([v['met'] for v in results.values()],[1,2,2,4])
        self.assertEqual(f.signature(rows),saved)
        for result in results.values():
            self.assertEqual((result['miss'],result['ifcs'],result['shapes']),(1,2,1))
            self.assertNotIn('k@7',result['calls'])
            self.assertNotIn('k@8',result['calls'])

    def test_geometry_does_not_erase_multiplicity(self):
        def h(*items):
            return f.mesh(dict(items={str(i):dict(triangle_hash=v) for i,v in enumerate(items)}))
        self.assertEqual(h('x','y'),h('y','x'))
        self.assertNotEqual(h('x'),h('x','x'))
        with self.assertRaises(ValueError):h(None)

    def test_first_submission_differs_from_first_valid(self):
        row=dict(first='failed',first_valid='met',ever_met=True,selected_met=True,normal=False,
            normal_met=False,state='withheld')
        counts=f.counts([row])
        self.assertEqual([counts[k] for k in ('first','first_valid_met','ever','chosen','normal')],[0,1,1,1,0])
