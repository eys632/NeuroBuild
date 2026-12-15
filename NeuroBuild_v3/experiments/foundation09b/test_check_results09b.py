"""Guard the distinction between a failed physical measurement and its expected value."""
import unittest

from check_results09b import audit_rows


class DisplayProofTests(unittest.TestCase):
    def setUp(self):
        ref = dict(id='xy',inputs={'p':20})
        state = dict(**ref,expected={'x':15},actual={'x':30},dimensions={'d':12},
                     metrics=[{'ok':False}],status='edit',success=False,reached=True)
        self.cases = [dict(group='sample',seed=101,side='a',arms={'ref':{'steps':[ref]},'B':{'steps':[state]}})]
        self.row = dict(key='sample-101-Ba',step='xy',inputs='{"p":20}',dimensions='{"d":12}',
                        targets='{"x":15}',actual='{"x":30}',measurements='1',differences='[{"ok":false}]',
                        status='edit',passed='False',reached='True')

    def test_observation_and_reference(self):
        self.assertEqual(audit_rows(self.cases,[self.row]),1)
        with self.assertRaisesRegex(ValueError,'targets'):
            audit_rows(self.cases,[dict(self.row,targets=self.row['actual'])])

    def test_missing_step(self):
        with self.assertRaisesRegex(ValueError,'missing exported states'):
            audit_rows(self.cases,[])

    def test_missing_difference(self):
        with self.assertRaisesRegex(ValueError,'state measurement'):
            audit_rows(self.cases,[dict(self.row,differences='[]')])
