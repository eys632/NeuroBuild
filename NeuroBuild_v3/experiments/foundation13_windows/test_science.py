"""Offline synthetic controls, original source commitments, blinded scoring."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import unittest

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import reconstruct as r
import score


def edit(trials, key, text, **fields):
    response = json.loads(trials[key])
    response.update(fields)
    response['message']['content'] = text
    trials[key] = r.encode(response)


class Reconstruction(unittest.TestCase):
    def test_published_and_local_fingerprints(self):
        evidence = r.audit()
        self.assertEqual(evidence['setup_and_suffix'],
                         '413212d02d12a3f709f73cbd0b55a80b408159b7659bf867aecf9eac380b7e72')
        self.assertEqual((evidence['first_suffix'], evidence['suffix_trials']), ('f8-b-101-D', 193))
        self.assertEqual(evidence['full'], '33592139408e47ff0cdcf71a68578569044513835944d00ec3c7d1f1fae33d9b')
        self.assertEqual(evidence['control_states'], 16320)
        counts = evidence['controls']
        self.assertEqual((counts['normal'], counts['alternative'], sum(counts.values())), (96, 96, 960))
        self.assertEqual(counts['swapped'], 96)

    def test_tasks_and_menu_only_intervention(self):
        plan, slots = r.packets(), r.schedule()
        self.assertEqual((len(plan), len(set(plan.values())), len(slots)), (290, 290, 288))
        self.assertEqual(list(plan)[2:], [s['key'] for s in slots])
        self.assertEqual({(s['family'], s['intent'], s['seed'], s['arm']) for s in slots},
                         set(product(range(1, 13), 'ab', (101, 202, 303), 'ABCD')))
        bundle = r.scene_data()
        for j in range(0, 288, 4):
            block = set()
            for slot in slots[j:j+4]:
                packet = json.loads(plan[slot['key']])
                self.assertEqual(packet['model'], 'qwen3.5:27b')
                self.assertEqual(packet['options'], dict(num_ctx=16384, num_predict=2048,
                                                         temperature=.2, top_p=.9, seed=slot['seed']))
                system, user = packet['messages']
                self.assertEqual(user['content'], bundle['texts'][str(slot['family']) + slot['intent']])
                lines = system['content'].splitlines(keepends=True)
                self.assertEqual('frame.joint' in lines[1], slot['arm'] in 'BD')
                self.assertEqual('joint' in lines[2], slot['arm'] in 'CD')
                system['content'] = ''.join(lines[:1] + lines[3:])
                block.add(r.encode(packet))
            self.assertEqual(len(block), 1)

    def test_order_suffix_and_content_tampering(self):
        plan = r.packets()
        with self.assertRaises((ValueError, RuntimeError)):
            r._suffix.from_original(dict(reversed(plan.items())))
        key = list(plan)[-1]
        plan[key] = plan[key].replace(b'"seed":303', b'"seed":202')
        with self.assertRaises((ValueError, RuntimeError)):
            r._suffix.from_original(plan)
        plan = r.packets()
        packet = json.loads(plan[key])
        packet['messages'][1]['content'] += '!'
        plan[key] = r.encode(packet)
        with self.assertRaisesRegex(ValueError, 'packet bytes'):
            r._suffix.from_original(plan)

    def test_no_linux_collector_imports(self):
        self.assertFalse(set(sys.modules) & {'ledger13', 'run13', 'run_r', 'live13',
                                            'dispatch10', 'stage10', 'ledger_r'})
        with self.assertRaisesRegex(ValueError, 'unexpected offline module'):
            r._pure_module(r.ORIGINAL / 'run13.py')


class Scoring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trials = score.mock_responses()
        cls.evidence = score.evaluate(cls.trials)

    def test_complete_independent_measurement(self):
        ev = self.evidence
        self.assertTrue(ev['mock'])
        self.assertEqual(len(ev['rows']), 288)
        for audit in (ev['quoted_contact'], *ev['common_menu']['audit'].values()):
            self.assertEqual((audit['states'], audit['measured'], audit['passed']), (4896,)*3)
            self.assertEqual((audit['common_n'], audit['common_pair_n']), (72, 36))
        for mode in ('official', 'quoted'):
            report = ev['summary'][mode]
            self.assertEqual(report['pairs']['DA']['pp'], 0)
            self.assertEqual(report['pairs']['DA']['both'], 36)
            for arm in 'ABCD':
                counts = report['arms'][arm]
                self.assertEqual((counts['n'], counts['any'], counts['all_seeds']), (72, 12, 12))
                self.assertEqual(counts['omit'], [33]*12)
                self.assertEqual(counts['by_family'], [3]*12)
                self.assertEqual(list(counts['by_type'].values()), [9]*4)

    def test_replay_in_fresh_process(self):
        raw = subprocess.check_output([sys.executable, '-I', '-B', str(r.HERE / 'score.py')],
                                      timeout=90)
        self.assertEqual(raw.decode().split()[-1], r.sha(r.encode(self.evidence)))

    def test_reject_displaced_contact_and_missing_state(self):
        rows = [dict(**row, original=row['official']) for row in self.evidence['rows']]
        first = deepcopy(rows[0])
        rows[0] = first
        states = first['original']['states']
        states['V']['hi'] += 1e-6
        with self.assertRaisesRegex(ValueError, 'geometry verdict'):
            r.contact_r.check_geometry(r.scene_data(), rows)
        del states['V']
        with self.assertRaisesRegex(ValueError, 'incomplete measured'):
            r.contact_r.check_geometry(r.scene_data(), rows)

    def test_supplemental_rules_do_not_replace_primary(self):
        responses = dict(self.trials)
        responses['f1-a-101-A'] = responses['f1-a-101-D']
        edit(responses, 'f1-a-202-A', '{"base":"frame.min","align":"min","offset":180+U}')
        responses['f1-a-303-D'] = responses['f1-b-303-D']
        ev = score.evaluate(responses)
        primary = ev['summary']['official']
        self.assertEqual(primary['pairs']['DA']['recovered'], [(1, 101), (1, 202)])
        self.assertEqual(primary['pairs']['DA']['lost'], [(1, 303)])
        self.assertEqual(primary['pairs']['DA']['pp'], 100/36)
        self.assertEqual(primary['arms']['D']['edit_loss'], 1)
        self.assertEqual(ev['summary']['quoted']['arms']['A']['pairs'], 35)
        self.assertEqual(ev['common_menu']['decomposition']['menu']['delta'], 1)
        self.assertEqual(ev['common_menu']['audit']['expanded']['arms']['A']['pairs'], 35)
        self.assertEqual(ev['common_menu']['violations'], {'recovered': 1})

    def test_json_references_numbers_truncation_remain_failures(self):
        responses = dict(self.trials)
        invalid = ['[', '{}', '{"base":"world.zero","align":"min","offset":0,"offset":1}']
        invalid.extend('{"base":"world.zero","align":"min","offset":' + v + '}'
                       for v in ['true', '1e999', '1000001', '"@missing"', '"@target"', '"1/0"'])
        for key, message in zip(responses, invalid):
            edit(responses, key, message)
        edit(responses, list(responses)[-1], 'partial', done_reason='length')
        out = score.evaluate(responses)
        self.assertEqual(len(out['rows']), 288)
        for row in out['rows'][:len(invalid)] + out['rows'][-1:]:
            self.assertFalse(row['official']['final'])
            self.assertEqual(len(row['official']['states']), 17)
        self.assertEqual(out['rows'][-1]['envelope'], 'truncated')
        self.assertEqual(out['common_menu']['audit']['original']['successful'], 288-len(invalid)-1)

    def test_envelope_loss_is_technical_stop(self):
        cases = [dict(list(self.trials.items())[:-1]), dict(reversed(self.trials.items()))]
        for bad in [b'', b'{"done":true,"done":true}', b'{"error":"unavailable"}', b'null']:
            cases.append(dict(self.trials, **{next(iter(self.trials)): bad}))
        mixed = dict(self.trials)
        edit(mixed, next(iter(mixed)), '{}', mock=False)
        for responses in [*cases, mixed]:
            with self.assertRaises(ValueError):
                score.evaluate(responses)


if __name__ == '__main__':
    unittest.main()
