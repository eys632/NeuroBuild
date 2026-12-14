"""Offline checks with synthetic responses. No CAD worker, network or result files."""
from itertools import product
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

import core
import checks
import collect
import controls
import designs
import diagnostics
import links
from probes import ALT, BAD, EX, LEGAL, PILOT, STOCK


class Protocol(unittest.TestCase):
    def test_fresh_ids_exclude_exact_names_only(self):
        taken = {'u', 'a', 'ab0', 'ab_', 'body', 'Z9', 'a'*32}
        pattern = re.compile(core.fresh_pattern(taken))
        samples = ['', 'bod', 'body1', 'Z', 'Z9_', 'u0', 'U', 'a'*31, 'b'*32, 'x'*33,
                   '한글', '_v', 'v@', 'x\n', *taken]
        for n in range(1, 5):
            samples.extend(map(''.join, product('ab_0', repeat=n)))
        for name in samples:
            legal = bool(re.fullmatch('[a-zA-Z][a-zA-Z0-9_]{0,31}', name)) and name not in taken
            self.assertEqual(bool(pattern.fullmatch(name)), legal, name)

    def test_alternatives_schema_and_parser(self):
        schema = core.constraint(PILOT, STOCK)
        for key, item in LEGAL.items():
            with self.subTest(allowed=key):
                self.assertTrue(controls.matches(item, schema))
                result = core.parse_step(PILOT, STOCK, core.string(item))
                self.assertEqual(result, None if item == core.FINISH else item)
        bad = dict(BAD, bool_number=dict(ALT, width=True), finish_int={'finish': 1},
                   finish_extra={'finish': True, 'op': 'cut'})
        for key, item in bad.items():
            with self.subTest(blocked=key):
                self.assertFalse(controls.matches(item, schema))
                with self.assertRaises(core.lang.Problem):
                    core.parse_step(PILOT, STOCK, core.string(item))

    def test_dynamic_references(self):
        self.assertNotIn('extrude', core.options(PILOT, [])['ops'])
        self.assertIn('extrude', core.options(PILOT, STOCK[:1])['ops'])
        self.assertNotIn('cut', core.options(PILOT, STOCK[:2])['ops'])
        guard = dict(id='valid', op='>', left='@s', right=0)
        prefix = [*STOCK, guard]
        self.assertEqual(core.state(PILOT, prefix)['missing'], ['o'])
        item = dict(EX, vector=[0, 0, '@valid'])
        self.assertFalse(controls.matches(item, core.constraint(PILOT, prefix)))
        with self.assertRaises(core.lang.Problem):
            core.parse_step(PILOT, prefix, core.string(item))
        self.assertFalse(core.state(PILOT, prefix+[LEGAL['output']])['missing'])

    def test_same_messages_options_seed_and_remaining_budget(self):
        commands = [*STOCK, LEGAL['output']]
        self.assertEqual(len(controls.inject(PILOT, commands)), len(commands)+1)
        for step in range(len(commands)+1):
            prefix = commands[:step]
            b, c = [core.packet(g, PILOT, prefix, 57, 100-step) for g in 'BC']
            self.assertEqual(c.pop('format'), core.constraint(PILOT, prefix))
            self.assertEqual(c, b)
            self.assertEqual(b['options']['seed'], 57+step)
            self.assertEqual(b['options']['num_predict'], 100-step)

    def test_exactly_one_response(self):
        self.assertIsNone(core.parse_step(PILOT, [], '```json\n{"finish":true}\n```'))
        for bad in ('{"finish":true,"finish":true}', '{}{}', '[{"finish":true}]',
                    '{"finish":true} ok', ' '*24576+'{"finish":true}'):
            with self.assertRaises(core.lang.Problem):
                core.parse_step(PILOT, [], bad)


class Completion(unittest.TestCase):
    def simulate(self, commands, tokens=1, seconds=.1, reason='stop'):
        replies = [([dict(eval_count=tokens, seconds=seconds, done_reason=reason)],
                    core.string(item)) for item in commands]
        with patch.object(collect, 'exchange', side_effect=replies) as fake:
            result = collect.design(Path('synthetic'), PILOT, 'B', 57, offline=True)
            self.assertEqual(fake.call_count, len(replies))
        return result

    def test_early_finish_and_complete_submission(self):
        early = self.simulate([STOCK[0], core.FINISH])
        self.assertEqual(early['stage'], 'early')
        self.assertEqual(early['count'], 0)
        complete = self.simulate([*STOCK, LEGAL['output'], core.FINISH])
        self.assertEqual(complete['stage'], 'ready')
        self.assertTrue(complete['finished'] and complete['submitted'])
        self.assertEqual(complete['count'], len(STOCK)+1)

    def test_last_call_for_finish(self):
        self.assertEqual((core.MAX_COMMANDS, core.MAX_CALLS), (64, 65))
        prefix = [dict(id='n'+str(i), op='+', left='@s', right=i) for i in range(62)]
        full = [*prefix, STOCK[0], dict(EX, id='o', vector=[0, 0, 10])]
        self.assertEqual(self.simulate([*full, core.FINISH])['stage'], 'ready')
        with self.assertRaises(core.lang.Problem) as error:
            core.parse_step(PILOT, full, core.string(ALT))
        self.assertEqual(error.exception.stage, 'budget')

    def test_no_extra_request_on_limits(self):
        self.assertEqual((core.BUDGET, core.SECONDS), (2048, 180))
        exhausted = self.simulate([STOCK[0]], tokens=2048)
        self.assertEqual((exhausted['stage'], exhausted['reason']), ('budget', 'tokens'))
        timeout = self.simulate([STOCK[0]], seconds=181)
        self.assertEqual((timeout['stage'], timeout['reason']), ('budget', 'wait'))
        truncated = self.simulate([core.FINISH], reason='length')
        self.assertEqual(truncated['stage'], 'truncated')
        self.assertFalse(truncated['finished'])


class EditSchedule(unittest.TestCase):
    def test_reused_and_new_cases(self):
        self.assertEqual((len(designs.PREVIOUS), len(designs.NEW), len(designs.TASKS)), (12, 6, 18))
        for case, task in designs.PREVIOUS.items():
            initial = task['inputs']
            self.assertEqual(checks.sequence(case, initial), checks.prior.sequence(case, initial))
        self.assertEqual(designs.NEW['lean']['inputs'], designs.NEW['ratio']['inputs'])
        for case, task in designs.NEW.items():
            with self.subTest(case=case):
                states = {None: task['inputs']}
                for stage, parent, edit in checks.sequence(case, task['inputs']):
                    self.assertNotIn(stage, states)
                    self.assertLessEqual(len(edit), 1)
                    self.assertTrue(edit.keys() <= states[parent].keys())
                    states[stage] = {**states[parent], **edit}
                    self.assertTrue(checks.allowed(case, states[stage]))
                self.assertEqual(states['xy'], states['yx'])
                for back in ('xy_back', 'yx_back'):
                    self.assertEqual(states[back], states['start'])
                self.assertNotEqual(states['extra'], states['xy'])
                for stage, parent, k, value, invalid in checks.boundaries(case):
                    self.assertEqual(states[stage][k], value)
                    for v in invalid:
                        self.assertFalse(checks.allowed(case, {**states[parent], k:v}))

    def test_equality_boundary_moves(self):
        for radius in (326, 342, 354):
            self.assertTrue(checks.allowed('ring', dict(R=radius, r=radius-75)))
            self.assertFalse(checks.allowed('ring', dict(R=radius, r=radius-74)))


class DependencyChecks(unittest.TestCase):
    def test_reachability_cancellation_guards_and_measurements(self):
        t = dict(inputs=dict(alpha=400, beta=20), outputs=['p', 'q'])
        commands = [
            dict(id='dead', op='+', left='@alpha', right=20),
            dict(id='gain', op='*', left='@beta', right=2),
            dict(id='minimum', op='>', left='@gain', right=10),
            dict(id='null', op='-', left='@alpha', right='@alpha'),
            dict(id='base', op='rect', origin=['@null', 0, 0], width=70, depth=100),
            dict(id='q', op='extrude', profile='@base', vector=[0, 0, 200]),
            dict(id='p', op='translate', shape='@q', vector=['@alpha', 0, 0])]

        def obs(x):
            box = dict(bounds=[0, 0, 0, 70, 100, 200], volume=1400000, sha256='base', valid=True)
            moved = dict(box, bounds=[x, 0, 0, x+70, 100, 200], sha256=str(x))
            return dict(objects=dict(p=moved, q=box), metrics=[dict(label='x', target=x, actual=x, ok=True)])

        result = dict(steps=dict(start=dict(p=t['inputs']), x=dict(p=dict(alpha=450, beta=20)),
                                 y=dict(p=dict(alpha=400, beta=40))))
        analysis = links.analyze(t, commands, result, dict(start=obs(400), x=obs(450), y=obs(400)))
        self.assertEqual(analysis['unused_math'], ['dead'])
        self.assertEqual(analysis['guard_only_math'], ['gain'])
        a, b = (analysis['inputs'][name] for name in ('alpha', 'beta'))
        self.assertEqual(a['outputs'], ['p', 'q'])
        self.assertEqual(a['flat_outputs'], ['q'])
        self.assertEqual(a['cancellations'][0]['name'], 'null')
        self.assertEqual(a['metrics'][0]['target'], [400, 450])
        self.assertIs(a['measurements']['p']['measured_change'], True)
        self.assertIs(a['measurements']['q']['measured_change'], False)
        self.assertTrue(b['guard_only'])
        self.assertEqual(b['guards'], ['minimum'])
        self.assertFalse(b['outputs'])
        for n in range(len(commands)+1):
            row = links.analyze(t, commands[:n], {}, {})
            json.dumps(row, allow_nan=False)
            self.assertEqual(not row['missing_outputs'], n == len(commands))
            self.assertEqual(row['inputs']['alpha']['measurements']['p']['status'], 'unmeasured')


class ReadingDiagnostics(unittest.TestCase):
    def test_public_prompts_and_transfer(self):
        report = diagnostics.verify()
        self.assertTrue(report['passed'])
        self.assertEqual(report['cases'], 6)
        answer = diagnostics.reading.READ['r1']['answer']
        fixed = diagnostics.score('r1', 3, json.dumps(dict(answer, value=str(answer['value']))))
        self.assertTrue(fixed['numeric'])
        self.assertFalse(fixed['portable'])

    def test_numbers_only_and_bounded_arithmetic(self):
        for text in ('{"value":true}', '{"value":NaN}', '{"value":1,"value":1}', '{"value":"2"}'):
            self.assertFalse(diagnostics.score('r1', 4, text)['syntax'])
        self.assertAlmostEqual(diagnostics._calculate('a + 3*sin(30) - 8/2/2', {'a': 5}), 4.5)
        for bad in ('1 / 0', '4 ** 2', '1+2a', '1e6', '1000000000 + 1', 'obj.unknown'):
            with self.assertRaises(ValueError):
                diagnostics._calculate(bad, {})


if __name__ == '__main__':
    unittest.main()
