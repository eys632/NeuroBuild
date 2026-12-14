"""No CAD or model. Check syntax, explicit wiring, expansion and F2 guard behavior."""
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shapes as g

T = dict(request='private intent', inputs={'t': 50}, outputs=['v'])
D = dict(d='independent length')
P = dict(id='p', op='rect', origin=[0, 0, 0], width='@d', depth=20)
V = dict(id='v', op='extrude', profile='@p', vector=[0, 0, '@t'])


def compile_rows(items, mode='G2', trace=None):
    return g.compile_g(mode, json.dumps(items), T, D, trace)


class TestShapes(unittest.TestCase):
    def test_same_public_packet(self):
        old = g.old.messages('G', T, D, 'public')
        for mode in g.MODES:
            packet = g.messages(mode, T, D, 'public')
            self.assertEqual(packet[1], old[1])
            self.assertNotIn(T['request'], str(packet))
            if mode == 'G0':
                self.assertEqual(packet, old)
            text = packet[0]['content']
            example = text[text.index('[\n'):].split('\n' + g.old.G_NOTE)[0]
            rows = g.compile_g(mode, example, T, D)
            self.assertEqual(len(rows), 4)
            self.assertEqual(rows[-1][0], 'v')
            for n in [44, 45, 61]:
                flags = g.lang.inspect_values(rows, dict(t=n, d=10))
                self.assertEqual(flags['valid']['ok'], n >= 45)
                self.assertIn(['*', '@t', 3], [args for _, args in rows])

    def test_f2_compatibility(self):
        for text in [json.dumps([P, V]), g.lang.emit('F2', g.old.spec.EXAMPLE)]:
            reference = g.old.geometry(text, T, D)
            for mode in g.MODES:
                self.assertEqual(g.compile_g(mode, text, T, D), reference)

    def test_expression_precedence_and_sign(self):
        x = dict(P, origin=['-d/2', 'sin(@t) + 2*3', 0])
        with self.assertRaises(g.Problem):
            compile_rows([x, V], 'G0')
        rows = compile_rows([x, V], 'G1')
        self.assertEqual([args[0] for _, args in rows], ['-', '/', 'sin', '*', '+', 'rect', 'extrude'])
        self.assertEqual(rows[0][1], ['-', 0, '@d'])
        self.assertEqual(rows[1][1], ['/', '@' + rows[0][0], 2])
        self.assertEqual(rows[2][1], ['sin', '@t'])
        self.assertEqual(rows[-1], ['v', ['extrude', '@p', [0, 0, '@t']]])

    def test_nesting_map_and_order(self):
        inside = dict(op='extrude', profile=dict(op='circle', center=[0,0,0],
                                                normal=[0,1,0], radius='d/2'),
                      vector=[0,'@t',0])
        o = dict(id='v', op='cut', base=inside, tool=dict(inside, vector=[0,8,0]))
        with self.assertRaises(g.Problem):
            compile_rows([o], 'G1')
        trace = {}
        rows = compile_rows([o], trace=trace)
        self.assertEqual(trace['nested'], 4)
        self.assertEqual(trace['inline'], 2)
        self.assertEqual(trace['map'][0]['path'], '$[0].base.profile.radius')
        self.assertTrue(all(x['outputs'] == ['v'] for x in trace['map']))
        self.assertEqual(rows[-1], ['v', ['cut', '@' + rows[2][0], '@' + rows[5][0]]])
        self.assertEqual(rows[1][1][2], [0, 1, 0])

    def test_shared_explicit_shape(self):
        source = [P, dict(V, id='s'), dict(id='v', op='union', left='@s',
                                          right=dict(op='translate', shape='@s', vector=['d/2',0,0]))]
        rows = compile_rows(source)
        self.assertEqual([k for k, _ in rows[:2]], ['p', 's'])
        self.assertEqual(rows[-1][1][1], '@s')
        self.assertEqual(rows[-2][1][1], '@s')

    def test_no_auto_capture(self):
        x = dict(P, width='d+1')
        y = dict(id='tmpG0', op='+', left=1, right=2)
        rows = compile_rows([x, V, y])
        self.assertNotEqual(rows[0][0], 'tmpG0')
        with self.assertRaisesRegex(g.Problem, 'unresolved'):
            compile_rows([x, dict(V, vector=[0,0,'@tmpG0'])])

    def test_no_inference(self):
        for rows in [[P, dict(V, id='result')], [P, V, V], [V, P],
                     [P, dict(V, vector=[0, 0, '@p'])],
                     [P, dict(V, profile=P)],
                     [dict(V, profile=dict(op='+', left=1, right=2))],
                     [dict(P, width='x*2'), V, dict(id='x', op='+', left=1, right=2)]]:
            with self.subTest(rows=rows), self.assertRaises(g.Problem):
                compile_rows(rows)

    def test_reject_scalar_escapes(self):
        for x in ['1 2', '@@d', '2d', 'd@d', 'sin(90,0)', 'print(t)', 't**2', '1e999',
                  't' + '+1'*17, ' '*200 + 't', [], {}, True, None, float('nan'), float('inf')]:
            with self.subTest(x=x), self.assertRaises(g.Problem):
                compile_rows([dict(P, width=x), V])
        for text in ['[{"id":"p","op":"circle","op":"rect"}]',
                     '['*2000 + ']'*2000, '[' + ' '*24576 + ']', '[', '\ud800']:
            with self.assertRaises(g.Problem):
                g.compile_g('G2', text, T, D)

    def test_numeric_check_at_each_edit(self):
        rows = compile_rows([dict(P, width='30/(t-d)'), V])
        self.assertEqual(g.lang.inspect_values(rows, {'t':50, 'd':10}), {})
        with self.assertRaisesRegex(g.Problem, 'division by zero'):
            g.lang.inspect_values(rows, {'t':50, 'd':50})

    def test_budget(self):
        def source(n):
            return [dict(id='x'+str(i), op='+', left=1, right=2) for i in range(n)]
        self.assertEqual(len(compile_rows(source(61) + [dict(P, width='d*2'), V])), 64)
        trace = {}
        with self.assertRaises(g.Problem):
            compile_rows(source(62) + [dict(P, width='d*2'), V], trace=trace)
        self.assertEqual(trace['limit'], 'expanded_commands')
        with self.assertRaises(g.Problem):
            compile_rows(source(63) + [P,V], trace=trace)
        self.assertEqual(trace['limit'], 'source_commands')
        shape = dict(op='extrude', profile='@p', vector=[0,0,1])
        for _ in range(7):
            shape = dict(op='translate', shape=shape, vector=[1,0,0])
        o = dict(id='v', op='translate', shape=shape, vector=[0,1,0])
        self.assertEqual(len(compile_rows([P,o])), 10)
        with self.assertRaises(g.Problem):
            compile_rows([P,dict(o, shape=dict(op='translate', shape=shape, vector=[0,1,0]))])


if __name__ == '__main__':
    unittest.main()
