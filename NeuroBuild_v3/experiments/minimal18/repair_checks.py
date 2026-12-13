"""Host checks for the B roster, provenance, missing rows and marker integrity. No geometric computation."""
import unittest
from . import repair as r
from .protocol import LAB, OLD, core, read, digest


class ControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (r.WORK/'frozen.sha256').exists():
            raise unittest.SkipTest('local controlled replay is not frozen')
        cls.plan=r.frozen()
        cls.rows=cls.plan['order']

    def test_preserve_prior_versions(self):
        self.assertEqual(len(self.rows),26)
        self.assertEqual(len({x['job_id'] for x in self.rows}),26)
        self.assertEqual(self.plan['settings']['options'],core.OPTIONS)
        self.assertEqual(self.plan['policy']['model_calls'],1)
        self.assertEqual(self.plan['policy']['attempts'],1)
        self.assertFalse(self.plan['policy']['auto_approval'])
        self.assertEqual(self.plan['model']['digest'],read(OLD/'frozen.json')['arms']['W']['digest'])
        self.assertEqual(self.plan['settings']['library'],core.bim_knowledge.LIBRARY_HASH)
        self.assertEqual(self.plan['code'][(LAB/'policy.json').relative_to(r.ROOT).as_posix()],r.sha(LAB/'policy.json'))

    def test_pair_identity_and_arm_order(self):
        for i in range(0,len(self.rows),2):
            a,b=self.rows[i:i+2]
            self.assertEqual([a['arm'],b['arm']],list('GT' if i%4==0 else 'TG'))
            self.assertNotEqual(a['job_id'],b['job_id'])
            self.assertEqual(a['cap'],3072)
            self.assertEqual(a['prompt_sha256'],b['prompt_sha256'])
            self.assertEqual(a['shared_sha256'],b['shared_sha256'])
            self.assertNotEqual(a['system_sha256'],b['system_sha256'])
            self.assertEqual(r.bound(a),r.bound(b))
        self.assertEqual(r.systems('T'),r.systems('G')+r.space.HELP)
        self.assertNotIn('space.place',r.systems('G'))

    def test_wrong_inputs_fail_closed(self):
        for field in ('shared_sha256','system_sha256','prompt_sha256','cap','seed'):
            altered=dict(self.rows[0])
            altered[field]='wrong'
            with self.assertRaises(ValueError,msg=field):r.bound(altered)
        with self.assertRaises(ValueError):r.systems('W')

    def test_no_evaluation_metadata_or_truncation(self):
        counts={}
        for row in self.rows[::2]:
            p,raw=r.bound(row)
            x=p['payload']
            counts[p['subset']]=counts.get(p['subset'],0)+1
            self.assertNotIn('key',x)
            self.assertTrue(set(x).isdisjoint({'seed','case','grade','arm','subset','score','reference_solution'}))
            self.assertEqual(x['original_hash'],digest(raw))
            self.assertEqual(x['source_conditions']['omissions'],{})
            self.assertEqual(x['failed_code'].encode(),(r.WORK/'inputs'/p['key']/'prior.py').read_bytes())
            self.assertEqual(len(core.compact(x).encode()),row['bytes'])
            self.assertLessEqual(row['bytes']+len(r.systems('T').encode())+256+row['cap'],core.OPTIONS['num_ctx'])
        self.assertEqual(counts,dict(position=4,other=4,auxiliary=1,new=4))

    def test_historical_measurements(self):
        expected=read(r.prior.WORK/'summary.json')['rows']
        for p in self.rows[::2]:
            if p['subset']=='new':continue
            key=p['key']
            before=next(x['before'] for x in expected if x['key']==key)
            where=r.WORK/'historical'/key
            self.assertEqual(before['candidate'],r.sha(where/'candidate.ifc'))
            rec=read(where/'axes.json')
            self.assertEqual(rec['sha256'],before['candidate'])
            for k in ('error_m','norm_m','mesh'):
                self.assertEqual(rec['evidence'][k],before[k])

    def test_registered_synthetic_failures(self):
        rules=read(r.WORK/'synthetic'/'rules.json')
        self.assertEqual(len(rules['rules']),4)
        for row in self.rows[::2]:
            if row['subset']!='new':continue
            p,raw=r.bound(row)
            base=r.WORK/'synthetic-precheck'/row['key']
            axes=read(base/'axes.json')
            self.assertEqual(axes['sha256'],p['payload']['failed_candidate_sha256'])
            self.assertIs(axes['evidence']['zero'],False)
            required=read(base/'judgment.json')['required']
            self.assertEqual([k for k,v in required.items() if not v],['position'])
            self.assertEqual(digest(raw),r.sha(r.WORK/'synthetic/base/candidate.ifc'))

    def test_final_roster(self):
        if not (r.WORK/'grades.sha256.json').exists():self.skipTest('B not post-scored yet')
        r.check(r.WORK,read(r.WORK/'sealed.json')['files'])
        r.check(r.WORK,read(r.WORK/'grades.sha256.json'))
        results=read(r.WORK/'summary.json')
        self.assertEqual([x['job_id'] for x in results['rows']],[x['job_id'] for x in self.rows])
        for item in results['rows']:
            self.assertLessEqual(item['model_requests'],1)
            self.assertTrue(item['candidate_only'])
            self.assertFalse(item['normal'])
            self.assertEqual(bool(item['after']),item['scene_after'] is not None)
            if item['recovered']:
                self.assertTrue(item['after']['audit'])
                self.assertTrue(item['loss_observed'])
                self.assertEqual(item['lost'],[])
            if item['arm']=='G':
                self.assertFalse(item['tool_called'])


if __name__=='__main__':
    unittest.main()
