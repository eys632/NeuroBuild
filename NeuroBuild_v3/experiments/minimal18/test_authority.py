"""Guest-independent checks. No CAD or model invocations."""
import unittest
from . import authority as a
from .protocol import OLD, read, fingerprint


class Authority(unittest.TestCase):
    def test_registration_overlap(self):
        old=read(OLD/'transfer/truth.json')
        main=read(OLD/'inputs.json')['jobs']
        extra=read(OLD/'transfer/inputs.json')['jobs']
        rows=[(i+1,j)for i,j in enumerate(main)]+[(j['key'],j)for j in extra]
        self.assertEqual(len(rows),25)
        for case,j in rows:
            r=a.reference(case,j['request'],j['selected_ids'],old[str(case)])
            self.assertTrue(r['deny_other_prior_fields'])
            self.assertFalse(set(r['protected_selected'])&set(r['allowed']))

    def test_role_swap_rejected(self):
        with self.assertRaises(ValueError):
            a.reference('E3','Display',[a.T,a.B],dict(allowed={a.B:['name'],a.T:['move']},new=False))
        with self.assertRaises(ValueError):
            a.reference('E3','Display',[a.T],dict(allowed={a.T:['name'],a.B:['move']},new=False))
        with self.assertRaises(ValueError):
            a.reference('E3','Wrong',[a.T,a.B],dict(allowed={a.T:['name'],a.B:['move']},new=False))

    def test_opening_distinct_from_added_body(self):
        r=a.reference(3,'opening',[a.W],dict(allowed={a.W:['void']},new=True))
        self.assertEqual((r['physical_count'],r['host']),(0,a.W))
        r=a.reference(1,'new',[],dict(allowed={},new=True))
        self.assertEqual((r['physical_count'],r['host']),(None,None))
        with self.assertRaises(ValueError):
            a.reference('unregistered','',[],dict(allowed={},new=False))

    def test_missing_wrong_field_unknown(self):
        rule=dict(allowed={})
        data=dict(source='old',candidate='new',policy=fingerprint(rule),observed=dict(fields={}),
                  unknown=[],unmet=[],forbidden=[])
        def verdict(**overrides):
            return a.check(dict(data,**overrides),'old','new',rule)['state']
        self.assertEqual(verdict(),'pass')
        self.assertEqual(verdict(unknown=['incomplete graph']),'unverified')
        self.assertEqual(verdict(observed={}),'unverified')
        self.assertEqual(verdict(unmet=['missing name']),'fail')
        self.assertEqual(verdict(forbidden=['rotation'],unknown=['incomplete graph']),'fail')
        for field in ('candidate','source','policy','forbidden'):
            with self.assertRaises(ValueError):verdict(**{field:'foreign'})

    def test_no_result_no_credit(self):
        case=dict(case='x',key='key',original=b'bytes',request='x',selection=[],rule={},
                  attempts=[dict(attempt=1)])
        result=a.analyze(**case,choice=dict(normal=False,selected=None))
        self.assertEqual(result['attempts'][0]['state'],'unverified')
        with self.assertRaises(ValueError):a.analyze(**case,choice=dict(normal=True,selected=1,candidate_id='other'))

if __name__=='__main__':unittest.main()
