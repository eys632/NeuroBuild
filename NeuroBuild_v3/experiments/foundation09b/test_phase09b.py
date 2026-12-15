"""No live calls. Synthetic checks for the phase boundary and original compiler."""
import unittest
from datetime import datetime, timedelta

from phase09b import (KST, PHASE, BUDGET_SHA, PARENT, ROOT, HERE, assemble, ledger,
                      evaluate, encode, private)
from relations09b import quantities
from run09b import allowed, adapter
import collector09
import live09


class FollowupTests(unittest.TestCase):
    def test_private_ledger(self):
        old = collector09._RUNS
        targets = {str(x):None for x in range(21)}
        module, args = ledger({'fingerprints':{'source':'x'}}, targets)
        self.assertEqual(module._BUDGET,21)
        self.assertEqual(module._SOURCE.joinpath(*module._RUNS,args[0]), ROOT)
        self.assertEqual(args[1]['budget'], BUDGET_SHA)
        self.assertEqual(collector09._BUDGET,396)
        self.assertEqual(old,collector09._RUNS)

    def test_service_roots(self):
        live = adapter()
        self.assertEqual(live.LAB, ROOT)
        self.assertNotEqual(live.LAB,live09.LAB)
        self.assertIs(live.config,live09.config)
        self.assertEqual(live.EXE,live09.EXE)
        self.assertEqual(live.MODELS,live09.MODELS)
        with self.assertRaises(ValueError):
            live._directory(PARENT/'unapproved')
        with self.assertRaises(ValueError):
            private('other')

    def test_schedule(self):
        now = datetime.now(KST)
        win = dict(run=PHASE,exclusive=True,budget=BUDGET_SHA,
                   start=(now-timedelta(minutes=1)).isoformat(),end=(now+timedelta(minutes=1)).isoformat())
        self.assertTrue(allowed(win))
        for override in [dict(exclusive=False),dict(end=win['start']),dict(budget='other'),dict(run='other')]:
            self.assertFalse(allowed(dict(win,**override)))

    def test_local_vocabulary_and_expression(self):
        task = dict(inputs={'W':200},outputs=['o'])
        first = encode({'definitions':{'d':{'from':'원점','to':'보강판 중심','axis':'+X','unit':'mm'}},
                        'expressions':{'d':'W/2'}}).decode()
        rule = evaluate('보강판의 중심을 고정해.', ('W',), ('o',), first)
        original = private('contract09')
        self.assertNotIn('보강판',original.WORDS)
        outcome = assemble(first,rule,task,dict(stage='uncertain',text=None))
        self.assertEqual(outcome['errors'],{'G':'uncertain'})
        self.assertEqual(original.r0.calculate(outcome['trees'],task['inputs']),{'d':100})
        self.assertNotIn('보강판',private('contract09').WORDS)
        refused = evaluate('끝을 고정해.', ('W',), ('o',), first)
        with self.assertRaises(ValueError):
            assemble(first,refused,task,dict(stage='ok',text='[]'))

    def test_position_distinct_from_extent(self):
        for b in (480,567):
            origin, size = quantities('corner','b',dict(L=720,B=b),{})
            self.assertEqual(origin[1]['e'],240)
            self.assertEqual(size[1]['e'],b-240)
            self.assertEqual(origin[1]==size[1],b==480)
