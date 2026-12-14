"""Controls for the new measurement and construction code. No operational data."""
import unittest
import numpy as np
from . import cases, engine, measure, mesh, oracle, profiles


def ref(key):
    return measure.reference([dict(key=key, p=cases.variant(key))])


class Study(unittest.TestCase):
    def test_oracle_normals(self):
        for k in cases.CASES:
            for edit in (0,1):
                p=cases.variant(k,edit)
                xyz,n=oracle.probes(k,p)
                self.assertTrue(oracle.contains(k,p,xyz-.001*n).all())
                self.assertFalse(oracle.contains(k,p,xyz+.001*n).any())

    def test_one_parameter_edit(self):
        for k in cases.CASES:
            before,after=cases.variant(k),cases.variant(k,1)
            self.assertEqual(sum(before[x]!=after[x] for x in before),1)

    def test_shared_recipes(self):
        for k in cases.CASES:
            for edit in (0,1):
                p=cases.variant(k,edit)
                self.assertEqual(profiles.program('B',k,p)==profiles.program('C',k,p),
                                 k not in {'dome','bend','loft'})

    def test_positive(self):
        for k in ('box','oculus','arch','stairs'):
            self.assertTrue(measure.check(*mesh.build(k,cases.variant(k)),ref(k))['passed'])

    def test_open(self):
        v,f=mesh.build('box',cases.variant('box'))
        with self.assertRaisesRegex(ValueError,'unpaired'):
            measure.check(v,f[:-1],ref('box'))

    def test_inverted(self):
        v,f=mesh.build('box',cases.variant('box'))
        with self.assertRaisesRegex(ValueError,'inverted'):
            measure.check(v,[t[::-1] for t in f],ref('box'))

    def test_wrong_position_right_volume(self):
        v,f=mesh.build('box',cases.variant('box'))
        row=measure.check(np.array(v)+[0.,15.,0.],f,ref('box'))
        self.assertTrue(row['checks']['volume'])
        self.assertFalse(row['checks']['surface'])
        self.assertFalse(row['checks']['sides'])

    def test_old_dimension(self):
        v,f=mesh.build('oculus',cases.variant('oculus',1))
        row=measure.check(v,f,ref('oculus'))
        self.assertTrue(row['checks']['volume'])
        self.assertFalse(row['passed'])

    def test_blind_arch(self):
        # An intact 1 mm membrane on the back wall. Check the hidden defect.
        data=profiles.program('B','arch',cases.variant('arch'))
        data[1][-1][1]=200  # starts at y=-1, stops at 199
        s=engine.solid('B',data)
        r=measure.check(*engine.triangulate('B',s),ref('arch'),s.Volume,len(s.Solids))
        self.assertFalse(r['passed'])
        self.assertEqual(r['blocked'],81)
        self.assertTrue(all(v for k,v in r['checks'].items() if k!='passage'))

    def test_stair_missing(self):
        p=cases.variant('stairs')
        p['N']-=1
        r=measure.check(*mesh.build('stairs',p),ref('stairs'))
        self.assertFalse(r['checks']['components'])

    def test_duplicate_faces(self):
        v,f=mesh.build('cylinder',cases.variant('cylinder'))
        with self.assertRaisesRegex(ValueError,'unpaired'):
            measure.check(v,f+f,ref('cylinder'))
