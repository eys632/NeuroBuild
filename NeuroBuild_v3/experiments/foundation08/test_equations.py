import json
import unittest

from equations import Problem, check_r1, compile_r1
from interface import compose, lang, relation


class TestR1(unittest.TestCase):
    def solve(self, *rows, **inputs):
        dims = dict.fromkeys('de'[:len(rows)])
        return compile_r1(json.dumps(rows), dict(inputs=inputs), dims)

    def test_direct_compatibility(self):
        t = dict(inputs=dict(l=20, a=60), outputs=['shape'])
        dims = dict.fromkeys('de')
        direct = relation('{"d":"l*cos(a)","e":"-l/2"}', t, dims)
        r1, info = self.solve('-l/2=e', 'd=l*cos(a)', **t['inputs'])
        self.assertEqual(r1, direct)
        self.assertTrue(info['direct'])
        rows = [['tmpR0', ['rect', ['@e', 0, 0], '@d', 1]],
                ['shape', ['extrude', '@tmpR0', [0, 0, 4]]]]
        out, aliases = compose(t, r1, rows)
        self.assertEqual(compose(t, direct, rows), (out, aliases))
        self.assertNotIn('@tmpR0', aliases.values())
        lang.inspect_values(lang.parse('F2', out), t['inputs'])

    def test_both_sides_reversal(self):
        for s in ['d*2=l-d', 'l-d=d*2']:
            trees, trace = self.solve(s, l=12)
            self.assertTrue(trace['both_sides'])
            self.assertFalse(trace['direct'])
            self.assertEqual(trace['initial']['values'], {'d': 4})
            self.assertEqual(check_r1(trees, trace, {'l': 18})[0], {'d': 6})

    def test_coupled_roundtrip_and_edit(self):
        trees, trace = self.solve('d+e=l', 'd-e=k', l=80, k=40)
        self.assertTrue(trace['coupled'])
        self.assertFalse(trace['both_sides'])
        self.assertEqual(trace['initial']['values'], dict(d=60, e=20))
        data = json.loads(json.dumps([trees, trace]))
        values, test = check_r1(*data, dict(l=100, k=20))
        self.assertEqual(values, dict(d=60, e=40))
        self.assertEqual([r['residual'] for r in test['checks']], [0, 0])

    def test_input_dependent_coefficients(self):
        trees, trace = self.solve('cos(a)*d-sin(a)*e=40', 'sin(a)*d+cos(a)*e=5', a=0)
        v, _ = check_r1(trees, trace, dict(a=90))
        self.assertAlmostEqual(v['d'], 5)
        self.assertAlmostEqual(v['e'], -40)
        self.assertEqual(self.solve('d/s=5', s=2)[1]['initial']['values'], dict(d=10))

    def test_ill_conditioned_or_no_unique_solution(self):
        for rows in [('d=d',), ('1=2',), ('d*d=1',), ('d=d+1',), ('1e-10*d=1e-10',),
                     ('d=1', 'd=2'), ('d=1', 'd=1'), ('d+e=2', 'd+1.00000001*e=2')]:
            with self.subTest(rows=rows), self.assertRaises(Problem):
                self.solve(*rows)
        solution = self.solve('d*s+e=20', 'd+e=20', s=2)
        with self.assertRaisesRegex(Problem, 'no unique'):
            check_r1(*solution, dict(s=1))

    def test_reject_bad_formulae(self):
        for item in ('d=25/0', 'd=1/0*d', 'd=sin(d)', 'd=(d-d)*d+1', 'd=1/(d-d+2)',
                     'd=2x', 'd=3**2', 'd=unknown', 'd=1e1000', 'd=1001*1001', 'd==3',
                     'd=__import__("os")', 'd='+'1+'*17+'2', 'd='+'('*17+'1'+')'*17):
            with self.subTest(item=item), self.assertRaises(Problem):
                self.solve(item)
        for item in ('["d=1","e=2"]', '["d=1",]', '[true]', '{"d":1,"d":2}', '['*4097):
            with self.subTest(item=item[:30]), self.assertRaises(Problem):
                compile_r1(item, dict(inputs={}), dict(d=None))

    def test_substitution_is_not_oracle(self):
        trees, trace = self.solve('d=5', s=10)
        value, diag = check_r1(trees, trace, dict(s=20))
        self.assertEqual(diag['checks'][0]['residual'], 0)
        self.assertNotEqual(value['d'], 20/2)
        with self.assertRaisesRegex(Problem, 'residual'):
            check_r1(dict(d=10), trace, dict(s=20))

    def test_edit_arithmetic_and_scope(self):
        solution = self.solve('d=5/s', s=2)
        for params in [dict(s=0), dict(s=False), dict(s=float('inf')), dict(s=float('nan')),
                       dict(s=1e-8), dict(s=3, d=5), {}]:
            with self.subTest(params=params), self.assertRaises(Problem):
                check_r1(*solution, params)

    def test_expansion_budget(self):
        repeated = '(d+e)' + '*s'*14
        with self.assertRaises(Problem) as cm:
            self.solve(repeated + '=100', 'd-e=5', s=1.25)
        self.assertEqual(cm.exception.stage, 'expansion')
        self.assertGreater(cm.exception.trace['operations'], 64)


if __name__ == '__main__':
    unittest.main()
