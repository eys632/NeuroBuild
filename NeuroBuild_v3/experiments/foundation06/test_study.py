"""Offline Study 6 checks. Only public tasks, reference data and synthetic replies."""
from collections import Counter
from copy import deepcopy
from itertools import product
import math
import unittest

import interface as api
import cases
import judge
import schedule
import standards
import targets
import transport


class Expressions(unittest.TestCase):
    def test_precedence_units_and_unary(self):
        p = dict(h=600, a=30)
        expressions = {'h / 2 - 80 / 4 / 2': 290, '-(h - 12) * +2': -1176,
                       'sin(a) * h': 300, 'cos(2*a)*.5': .25, 'h': 600, 30: 30}
        for expr, expected in expressions.items():
            tree = api.parse_expr(expr, p)
            self.assertAlmostEqual(api.calculate({'d': tree}, p)['d'], expected)

    def test_closed_expression_and_budget(self):
        for bad in (True, [], None, 'd', 'x.y', 'x[0]', '@h', '3h', '1 2', 'cos()', 'sin(h,3)',
                    'abs(h)', '2**3', 'h//2', '1;2', 'h=10', 'NaN', '1e309', 1000001,
                    '('*17+'h'+')'*17, 'h+'*17+'1', ' '*200+'h'):
            with self.subTest(expr=bad), self.assertRaises(api.Problem):
                api.parse_expr(bad, {'h': 100})
        good = api.parse_expr('h+'*16+'1', {'h': 3})
        self.assertEqual(api.calculate(dict(d=good), dict(h=3)), dict(d=49))
        for expr in ('h/(h-h)', 'h*1000000'):
            with self.assertRaises(ArithmeticError):
                api.calculate(dict(d=api.parse_expr(expr, {'h': 3})), dict(h=3))

    def test_exact_relation_contract(self):
        t, dims = cases.TASKS['plane'], cases.DIMS['ray']
        self.assertEqual(api.relation('{"e":0,"d":"L"}', t, dims), dict(d='@L', e=0))
        for bad in ('{"d":0}', '{"d":1,"e":"d"}', '{"d":1,"d":1,"e":0}', '[]',
                    '{"d":"L","e":true}', '{"d":1,"e":0,"x":1}', '{"d":1,"e":0} 0'):
            with self.subTest(text=bad), self.assertRaises(api.Problem):
                api.relation(bad, t, dims)

    def test_substitution_with_preexisting_identifiers(self):
        t = dict(inputs=dict(tmpR0=10, h=600), outputs=['o'])
        dims = dict(d='', e='', f='')
        trees = api.relation('{"d":"h/2+tmpR0","e":"h","f":80}', t, dims)
        g = [['tmpR1', ['circle', ['@d', '@e', 0], [0, 0, 1], '@f']],
             ['o', ['extrude', '@tmpR1', [0, 0, '@h']]]]
        original = deepcopy(g)
        text, aliases = api.compose(t, trees, g)
        rows = api.geometry(text, t, {})
        self.assertEqual(g, original)
        self.assertEqual(len(rows), 4)
        self.assertEqual(len({k for k, _ in rows} | t['inputs'].keys()), 6)
        self.assertEqual(rows[0][1], ['/', '@h', 2])
        self.assertEqual(rows[1][1], ['+', '@'+rows[0][0], '@tmpR0'])
        self.assertEqual(aliases, {'@d': '@'+rows[1][0], '@e': '@h', '@f': 80})
        self.assertEqual(rows[-2][1], ['circle', [aliases['@d'], '@h', 0], [0, 0, 1], 80])
        self.assertEqual(rows[-1], g[-1])

    def test_final_f2_limits_and_role_types(self):
        t = cases.TASKS['lean']
        dims = cases.DIMS['incline']
        g = standards.G['incline']
        for bad in (g[::-1], [['u', g[0][1]], g[1]], [['d', g[0][1]], g[1]],
                    [g[0], ['o', ['extrude', '@d', [0, 0, 10]]]]):
            with self.assertRaises(api.Problem):
                api.geometry(api.lang.emit('F2', bad), t, dims)
        with self.assertRaises(api.Problem):
            api.geometry(standards.geometry_text('incline'), t, {})
        full = [[f'n{i}', ['+', i, 1]] for i in range(62)] + g
        rows = api.geometry(api.lang.emit('F2', full), t, dims)
        with self.assertRaises(api.Problem):
            api.compose(t, dict(d=('/', '@h', 2)), rows)


class PairDefinitions(unittest.TestCase):
    def test_identical_start_and_distinct_edited_goals(self):
        self.assertEqual((len(cases.PAIR), len(cases.TASKS), len(cases.NEW)), (6, 12, 6))
        for pair, (a, b) in cases.PAIR.items():
            with self.subTest(pair=pair):
                x, y = cases.TASKS[a], cases.TASKS[b]
                self.assertEqual(x['inputs'], y['inputs'])
                self.assertEqual(x['outputs'], y['outputs'])
                self.assertNotEqual(x['request'], y['request'])
                self.assertEqual(cases.DIMS[pair].keys(), targets.labels(pair).keys())
                p = x['inputs']
                self.assertEqual(targets.goals(a, p), targets.goals(b, p))
                left, right = (targets.states(k, p)['xy'] for k in (a, b))
                self.assertEqual(left, right)
                self.assertNotEqual(targets.goals(a, left), targets.goals(b, right))

    def test_paired_reference_equations_across_both_edit_orders(self):
        for name, task in cases.TASKS.items():
            with self.subTest(case=name):
                p, family = task['inputs'], cases.FAMILY[name]
                dims = cases.DIMS[family]
                tree = api.relation(standards.relation_text(name), task, dims)
                g = api.geometry(standards.geometry_text(family), task, dims)
                compiled, _ = api.compose(task, tree, g)
                rows = api.geometry(compiled, task, {})
                states = targets.states(name, p)
                self.assertEqual(states['xy'], states['yx'])
                for step in ('start', 'xy_back', 'yx_back'):
                    self.assertEqual(states[step], p)
                for step, parent, edit in targets.sequence(name, p):
                    self.assertEqual(len(edit), int(parent is not None))
                    self.assertEqual(states[step], {**(states[parent] if parent else p), **edit})
                    goals = targets.goals(name, states[step])
                    actual = api.calculate(tree, states[step])
                    for key in dims:
                        self.assertAlmostEqual(actual[key], goals[key], places=8)
                    flags = api.lang.inspect_values(rows, states[step])
                    self.assertTrue(all(f['ok'] for f in flags.values()))
                for step, parent, key, valid, invalid in targets.boundaries(name):
                    self.assertEqual(states[step][key], valid)
                    for value in invalid:
                        changed = {**states[parent], key:value}
                        self.assertFalse(targets.allowed(name, changed))
                        flags = api.lang.inspect_values(rows, changed)
                        self.assertTrue(any(not f['ok'] for f in flags.values()))

    def test_targets_by_independent_physical_identities(self):
        p = dict(h=629, t=241)
        self.assertEqual(p['h']+targets.goals('total', p)['d']+p['t'], 1200)
        self.assertEqual(2*targets.goals('clear', p)['d'], p['h'])
        p = dict(R=420, h=840)
        self.assertEqual(4*(p['R']-targets.goals('radial', p)['d']), p['R'])
        self.assertEqual(6*(p['R']-targets.goals('axial', p)['d']), p['h'])
        for angle in (-45, 0, 55):
            for case in ('orbit', 'plane'):
                v = targets.goals(case, dict(L=627, a=angle))
                self.assertAlmostEqual(math.degrees(math.atan2(v['e'], v['d'])), angle)
                self.assertAlmostEqual(math.hypot(v['d'], v['e']) if case=='orbit' else v['d'], 627)
        p = dict(L=8000, w=1400)
        self.assertEqual(targets.goals('edge', p), dict(d=1700, e=6500))
        self.assertEqual(targets.goals('mid', p), dict(d=2500, e=5500))

    def test_probes_vary_one_independent_dimension(self):
        for name, task in cases.TASKS.items():
            first, *later = targets.probes(name, task['inputs'])
            differences = []
            for p in later:
                changed = [(k, round(p[k]-v, 8)) for k, v in first.items() if p[k]!=v]
                self.assertEqual(len(changed), 1)
                differences.extend(changed)
            self.assertCountEqual(differences, product(first, (-43, 57)))


class Requests(unittest.TestCase):
    def test_balanced_schedule_and_shared_g(self):
        ordered = schedule.schedule()
        self.assertEqual(ordered, schedule.schedule())
        self.assertEqual(len(set(r['key'] for r in ordered)), 180)
        self.assertEqual([r['model_id'] for r in ordered], ['27']*45+['30']*90+['27']*45)
        for model in schedule.MODELS:
            for seed in (101, 202, 303):
                for pair, (a, b) in cases.PAIR.items():
                    rows = [r for r in ordered if (r['model_id'], r['seed'], r['pair']) == (model, seed, pair)]
                    self.assertEqual(Counter(r['mode'] for r in rows), dict(D=2, R=2, G=1))
                    for mode in 'DRG':
                        self.assertEqual({r['key'] for r in rows if r['mode']==mode},
                                         {judge.task_id(case, seed, model, mode) for case in (a, b)})

    def test_information_and_request_bytes(self):
        for r in schedule.schedule():
            pair, task, mode = r['pair'], cases.TASKS[r['case']], r['mode']
            body = schedule.request(r)
            self.assertEqual(body['model'], r['model'])
            self.assertEqual(body['options'], dict(temperature=.2, top_p=.9, num_ctx=16384,
                                                   num_predict=2048, seed=r['seed']))
            self.assertIs(body.get('think'), False if r['model']==transport.MODEL27 else None)
            self.assertEqual([x['role'] for x in body['messages']], ['system','user'])
            user = body['messages'][1]['content']
            self.assertIn(api.encode(task['inputs']).decode(), user)
            for label in cases.DIMS[pair].values():
                self.assertEqual(label in user, mode!='D')
            self.assertNotIn(standards.geometry_text(pair), user)
            if mode=='G':
                self.assertIn(cases.COMMON[pair], user)
                for k in cases.PAIR[pair]:
                    self.assertNotIn(cases.TASKS[k]['request'], user)
                    self.assertEqual(api.encode(body), api.encode(schedule.request(dict(r, case=k))))
            else:
                self.assertIn(task['request'], user)
                if mode=='D':
                    self.assertEqual(body['messages'], api.spec.prompt('F2', task))
                else:
                    self.assertEqual(body['messages'][0]['content'], api.R_PROMPT)
                    self.assertNotIn(cases.COMMON[pair], user)


class Decisions(unittest.TestCase):
    @staticmethod
    def plan(arm, r='{"d":"h/2"}', g=None, stage='ok'):
        def response(text, status='ok'):
            return dict(text=text, stage=status, calls=1, output=3, prompt=12, seconds=.25)
        direct = api.lang.emit('F2', [['p',['rect',[0,0,0],1,2]], ['o',['extrude','@p',[0,0,3]]]])
        samples = {'D': response(direct), 'G': response(standards.geometry_text('incline') if g is None else g),
                   'R': response(r, stage)}
        keys = {judge.task_id('ratio', 101, '30', m): samples[m] for m in arm if m in samples}
        return judge.plan(transport.MODEL30, '30', 'ratio', 101, arm, keys)

    def test_assigned_sources_and_cost_only(self):
        for arm, n in dict(ref=0, D=1, G=1, R=1, RG=2).items():
            job, text, error = self.plan(arm)
            self.assertIsNone(error)
            self.assertTrue(text)
            self.assertEqual(len(job['sources']), n)
            self.assertEqual(job['cost'], dict(calls=n, prompt=12*n, output=3*n, seconds=.25*n))
            self.assertIs(job['r_ok'], None if arm=='D' else True)

    def test_fixed_number_matches_only_initial_and_bad_geometry_keeps_r(self):
        job, text, error = self.plan('RG', r='{"d":300}')
        self.assertIsNone(error)
        self.assertTrue(text)
        self.assertTrue(job['series']['start']['r_pass'])
        self.assertFalse(job['series']['x']['r_pass'])
        self.assertFalse(job['r_ok'])
        job, text, error = self.plan('RG', g='[]')
        self.assertTrue(job['r_ok'])
        self.assertIsNone(text)
        self.assertEqual(error['stage'], 'G_syntax')
        job, text, error = self.plan('R', r='{"d":"1/(h-600)"}')
        self.assertIsNone(job['series']['start']['computed'])
        self.assertFalse(job['r_ok'])

    def test_unmeasured_and_transport_are_distinct(self):
        for failed in ('transport', 'truncated'):
            job, text, result = self.plan('R', stage=failed)
            self.assertIsNone(text)
            decision = judge.decide(job, result, {}, {'ok':True})
            self.assertIs(decision['environment'], failed=='transport')
            self.assertFalse(decision['success'])
            self.assertIsNone(decision['series']['x']['error']['d'])

    def test_replacement_direction_and_exceptions(self):
        def classify(r, g, combined=False, env=False, ref=True):
            group = {name:dict(success=value, environment=env) for name, value in
                     [('ref',ref), ('R',r), ('G',g), ('RG',combined)]}
            return judge.recovery(group)
        self.assertEqual(classify(False, True), 'replace_R')
        self.assertEqual(classify(True, False), 'replace_G')
        self.assertEqual(classify(True, True), 'either')
        self.assertEqual(classify(False, False), 'both')
        self.assertEqual(classify(True, True, True), 'success')
        self.assertEqual(classify(False, True, True), 'compensation_candidate')
        self.assertEqual(classify(True, False, env=True), 'environment')
        self.assertEqual(classify(True, False, ref=False), 'reference_failed')


if __name__ == '__main__':
    unittest.main()
