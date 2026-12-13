"""Offline tests: the IFCs remain opaque on the host. No guest or model calls."""
import unittest
from . import fixtures as f


class PairedDefinitions(unittest.TestCase):
    def test_reuse_and_reserved_variants(self):
        self.assertEqual(len(f.SPECS), 10)
        self.assertEqual(set(f.RECIPES) | {'both'}, {x for s in f.SPECS for x in s[3:5]})
        self.assertEqual(f.SPECS[0][3:5], tuple(reversed(f.SPECS[1][3:5])))
        self.assertEqual(f.SPECS[0][1], f.SPECS[1][1])
        self.assertNotEqual(f.SPECS[0][0], f.SPECS[1][0])
        self.assertEqual(f.SPECS[2][3], f.SPECS[9][3])
        self.assertEqual(f.SPECS[2][3], f.SPECS[3][3])
        self.assertEqual(len({s[-1] for s in f.SPECS}), len(f.SPECS))

    def test_probe_has_no_answers(self):
        program = f.probe([])
        for request, _, _, _, _, _ in f.SPECS:
            self.assertNotIn(request, program)
        for label in ('positive', 'negative', 'truth.json', 'South01', 'P10'):
            self.assertNotIn(label, program)


@unittest.skipUnless((f.PAIR/'sealed.json').exists(), 'private fixture archive unavailable')
class ObservedControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.jobs = f.check()
        cls.old = f.read(f.PAIR/'observation.json')
        cls.truth = f.read(f.PAIR/'truth.json')

    def row(self, index, side='positive'):
        offset = self.truth['P'+str(index)][side]
        item = self.jobs[index-1]['variants'][offset]
        return f.read((f.PAIR/item['filename']).parent/'observation.json')

    def test_controls_and_data_minimization(self):
        hashes = set()
        for index, job in enumerate(self.jobs, 1):
            truth = self.truth[job['key']]
            self.assertEqual(set(job), {'key','request','selected_ids','revision','filename','sha256',
                                        'runner','scene','variants'})
            for side in ('positive','negative'):
                row = self.row(index, side)
                hashes.add(row['sha256'])
                score = f.assess(index, self.old, row)
                self.assertTrue(all(score['requirements'].values()))
                self.assertEqual(score['passed'], side == 'positive')
                self.assertEqual(score['defect'], None if side == 'positive' else truth['defect'])
                self.assertEqual(row['verification']['status'], 'passed')
        self.assertEqual(len(hashes), 16)
        self.assertEqual(sum(t['positive'] for t in self.truth.values()), 5)
        self.assertEqual(self.row(1)['sha256'], f.digest(f.ARCHIVE.read_bytes()))
        self.assertEqual(self.row(1)['sha256'], self.row(2,'negative')['sha256'])
        self.assertEqual(self.row(2)['sha256'], self.row(1,'negative')['sha256'])

    def test_uncontrolled_changes_disqualify_both_controls(self):
        for side in ('positive','negative'):
            for key, value, hit in [('scope', 'invalid', 'graph_without'),
                                    ('scale', 1e-3, 'schema_units')]:
                row = self.row(1, side)
                row[key] = value
                with self.assertRaisesRegex(ValueError, hit):
                    f.assess(1,self.old,row)
            row = self.row(5,side)
            row['details']['overlaps'] = [[f.A, f.B]]
            with self.assertRaisesRegex(ValueError,'no_interpenetration'):
                f.assess(5,self.old,row)
            row = self.row(5,side)
            uid, = row['items'].keys()-self.old['items'].keys()
            row['items'][uid]['outside_m2'] = .01
            with self.assertRaisesRegex(ValueError,'placed_on_floor'):
                f.assess(5,self.old,row)
            row = self.row(9,side)
            row['items'][f.B]['name'] = 'unexpected'
            with self.assertRaisesRegex(ValueError,'original_names'):
                f.assess(9,self.old,row)

    def test_actual_joint_and_gap(self):
        contact, = self.row(6)['details']['new_pairs']
        self.assertAlmostEqual(contact['shared_face_m2'],.225)
        self.assertEqual(contact['volume_m3'],0.)
        self.assertEqual(contact['corners'],6)
        apart, = self.row(6,'negative')['details']['new_pairs']
        self.assertAlmostEqual(apart['distance_m'],.2)
        self.assertFalse(apart['one_region'])
        gaps = [next(iter(t['measured']['added'].values()))['gap'] for t in self.truth['P7']['observations']]
        self.assertEqual(sorted(v['signed_gap_m'] for v in gaps),[.5,.8])
        self.assertTrue(all(v['blocked_m2']==0 and v['facing_m']>0 for v in gaps))

    def test_linked_void_without_clear_section(self):
        for side, clear in (('positive',2.1), ('negative',0.)):
            row = self.row(8,side)
            v, = row['details']['voids']
            self.assertAlmostEqual(v['clear_m2'],clear)
            self.assertEqual(v['relation'],row['prior_links'][0])
            v['sill_m'] = .02
            with self.assertRaisesRegex(ValueError,'rectangle_from_floor'):
                f.assess(8,self.old,row)

    def test_same_bounds_distinct_orientation(self):
        a,b = [self.row(10, s)['items'][f.A] for s in ('positive','negative')]
        for k in ('min','max','centre','size','local'):
            self.assertEqual(a[k],b[k])
        self.assertNotEqual(a['matrix'], b['matrix'])
