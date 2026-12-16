"""Private-free schedule, physical edit and end-to-end mock checks."""
import json
import tempfile
import unittest
from pathlib import Path

import paths13
from controls13 import normal
from stats13 import result, encode, schedule
from scene_seal import scene_data
from plan13 import make_plan
import ledger13
from test_ledger13 import Mock
from packets import PILOT


class Study(unittest.TestCase):
    def test_packets_real_bytes_no_service(self):
        plan,audit = make_plan()
        self.assertEqual(set(audit['orders'].values()),{3})
        self.assertEqual(len(audit['common']),72)
        root = paths13.RUN/'tmp'
        root.mkdir(parents=True, mode=0o700, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as d:
            store,seal = Path(d),'5'*64
            with ledger13.books(store,seal,plan,mock=True,create=True):
                pass
            gpu = Mock(store,plan)
            ledger13.send(store,seal,plan,gpu,mock=True,progress=lambda *_:None)
            ledger13.save(gpu.out/'released.json', encode(dict(returned=True,monitor_ok=True,pending=None,
                          posts=290,samples=1,pilot_sha256=gpu.proof(PILOT),mock=True)))
            self.assertEqual(list(ledger13.read_complete(store,seal,plan,mock=True)),list(plan))

    def test_matched_contrasts_and_diagnostics(self):
        records = {s['key']:dict(state='confirmed', stage='ok', text=json.dumps(
            normal(s['family'],s['intent'],s['arm']))) for s in schedule()}
        records['f1-a-101-A']['text'] = '{"base":"frame.min","align":"min","offset":U+180}'
        records['f1-a-202-D']['text'] = '{"base":"frame.joint","align":"min","offset":"U+180"}'
        records['f1-a-303-D']['text'] = records['f1-b-303-D']['text']
        out = result(records,scene_data(),'0'*64)
        off,diag = out['summary'].values()
        self.assertEqual(off['pairs']['DA']['recovered'],[(1,101)])
        self.assertEqual(off['pairs']['DA']['lost'],[(1,202),(1,303)])
        self.assertEqual(off['pairs']['interaction']['delta'],-3)
        self.assertEqual(off['arms']['D']['doubled']['U'],1)
        self.assertEqual(off['arms']['D']['edit_loss'],1)
        self.assertEqual(diag['arms']['A']['pairs'],36)
        self.assertEqual(off['arms']['B']['by_type']['both'],9)
        self.assertEqual(off['arms']['D']['omit'][0],33)
        self.assertEqual(off['arms']['D']['subsets']['floor']['final'],6)
        self.assertEqual(sum(len(r['official']['states']) for r in out['rows']),4896)
        records['f1-a-101-A']['state']='uncertain'
        with self.assertRaises(ValueError):
            result(records,scene_data(),'0'*64)
