"""Offline tests on synthetic frame coordinates and scalar submissions."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grade12 as g


def scene(length='W', fixed=False):
    states = {}
    for k in g.ORDER:
        s = -12 + (-17 if k.endswith('m17') else 29 if k.endswith('p29') else 0)
        width = 50 if k in ('x', 'ux', 'xy', 'yx') or k.startswith('x_') else 36
        q = 8 if k in ('y', 'xy', 'yx', 'uy', 'extra2') else 6
        mid = 4 if fixed else s+width/2
        states[k] = dict(inputs={'S': s, length: width, 'Q': q}, lo=mid-q/2, hi=mid+q/2)
    return states


def ask(arm, base, states=None, axis='X', **fields):
    obj = dict(base=base, align='center', offset=0, size='Q')
    obj.update(fields)
    return g.grade(json.dumps(obj), arm, axis, scene() if states is None else states)


class Grade(unittest.TestCase):
    def test_same_compilation_on_every_edit(self):
        for arm, base in zip('ABC', ('S+W/2', 'W/2', 'frame.center')):
            with self.subTest(arm=arm), \
                 patch.object(g.grade11, '_decode', wraps=g.grade11._decode) as decode, \
                 patch.object(g.axis10, 'compile_axis', wraps=g.axis10.compile_axis) as compile_axis, \
                 patch.object(g.axis10, 'inspect_edit', wraps=g.axis10.inspect_edit) as inspect:
                result = ask(arm, base)
                self.assertTrue(result['all17'])
                self.assertEqual(result['expression']['base'], base)
                self.assertEqual(result['states']['start']['base'], 6)
                self.assertEqual(result['states']['x_m17']['base'], -4)
                self.assertEqual(result['states']['start'], result['states']['home2'])
                self.assertIsNone(result['first'])
                decode.assert_called_once()
                compile_axis.assert_called_once()
                self.assertEqual(inspect.call_count, 17)
                program, trace, _ = inspect.call_args.args
                self.assertTrue(all(call.args[0] is program for call in inspect.call_args_list))
                placement, = trace['placements']
                self.assertEqual(placement['raw']['op'], 'place')
                self.assertTrue(all(spec[0] in g.axis10.lang.MATH for _, spec in program))

    def test_public_names_and_alternative_equivalents(self):
        for length in 'WLDH':
            for axis in 'XYZ':
                state = scene(length)
                for anchor, offset in (('world.zero', 'S+'+length+'/2'), ('frame.min', '@'+length+'/2'),
                                       ('frame.center', 0), ('frame.max', '-'+length+'/2')):
                    with self.subTest(length=length, axis=axis, anchor=anchor):
                        r = ask('C', anchor, state, axis, offset=offset)
                        self.assertTrue(r['all17'])
                        self.assertEqual(r['states']['x']['base'],
                                         {'world.zero': 0, 'frame.min': -12,
                                          'frame.center': 13, 'frame.max': 38}[anchor])
        self.assertTrue(ask('C', 'frame.center', align='min', offset='-Q/2')['all17'])
        self.assertTrue(ask('C', 'frame.center', align='max', offset='@Q*sin(90)/2')['all17'])

    def test_world_fixed_and_frame_cancellation(self):
        states = scene(fixed=True)
        for arm, base, offset in (('A', 4, 0), ('B', '4-S', 0), ('C', 'world.zero', 4),
                                  ('C', 'frame.max', '4-S-W')):
            self.assertTrue(ask(arm, base, states, offset=offset)['all17'])
        frozen = ask('C', 'frame.min', states, offset=16)
        self.assertTrue(frozen['initial'] and frozen['final'])
        self.assertFalse(frozen['moved'] or frozen['all17'])
        self.assertEqual(frozen['first'], 'start_m17')
        self.assertEqual(frozen['states']['x_p29']['lo'], 30)

    def test_primary_and_move_verdict_are_independent(self):
        # The four moves use only the initial thickness. A fixed size misses resize edits.
        result = ask('B', 'W/2', size=6)
        self.assertTrue(result['initial'] and result['moved'])
        self.assertFalse(result['final'] or result['all17'])
        self.assertEqual(result['first'], 'xy')
        self.assertTrue(result['states']['home1']['ok'])
        # Failure of a scalar on some moves must not suppress later observations.
        r = ask('C', 'frame.center', offset='0/(S+29)')
        self.assertTrue(r['format_ok'] and r['final'])
        self.assertFalse(r['all17'] or r['moved'])
        self.assertIsNone(r['states']['start_m17']['base'])
        self.assertTrue(r['states']['x_p29']['ok'])

    def test_shared_limits_and_no_extra_charge_for_relative_base(self):
        for arm, base in zip('ABC', ('S+W/2'+'+0'*14, 'W/2'+'+0'*15, 'frame.center')):
            good = ask(arm, base, offset='0'+'+0'*16, size='@Q'+'+0'*16)
            self.assertTrue(good['all17'])
            self.assertFalse(ask(arm, base, offset='0'+'+0'*17)['format_ok'])
            if arm != 'C':
                self.assertFalse(ask(arm, base+'+0')['format_ok'])
            for size in (0, '-Q', 'Q*1000000', '1/0'):
                r = ask(arm, base, size=size)
                self.assertTrue(r['format_ok'] and r['reason'].startswith('range:'))
                self.assertFalse(r['initial'] or r['final'] or r['moved'])
        # A legal relative scalar can lead to an out-of-range global coordinate.
        self.assertTrue(ask('B', -1000000)['reason'].startswith('range:'))

    def test_schema_and_input_isolation(self):
        for bad in (0, 'WORLD.ZERO', 'frame.mid', '@S', 'frame.max+0', 'frame.center '):
            self.assertFalse(ask('C', bad)['format_ok'])
        for arm, base in zip('ABC', ('S+W/2', 'W/2', 'frame.center')):
            for bad in ('@slotbase', 'slotbase+1', '@tmpG0', 'tmpG0+Q', '@base', 'frame.min',
                        '1e309', 'W**2', '__import__("os")', [], None, True, {}, 1000001):
                result = ask(arm, base, offset=bad)
                self.assertFalse(result['format_ok'])
                self.assertTrue(all(s['lo'] is None and not s['ok'] for s in result['states'].values()))
            for text in ('{}', 'null', '[]', '0'*24577, '{"base":true}',
                         '{"base":1,"align":"min","size":1,"offset":0,"offset":0}',
                         '{"base":0,"align":"min","size":1,"offset":NaN}'):
                self.assertFalse(g.grade(text, arm, 'Y', scene())['format_ok'])
            self.assertFalse(ask(arm, base, op='place')['format_ok'])
            self.assertFalse(ask(arm, base, align='middle')['format_ok'])
        for arm in 'AB':
            self.assertFalse(ask(arm, 'frame.max')['format_ok'])

    def test_tolerance_and_missing_state(self):
        states = scene(fixed=True)
        for state in states.values():
            state.update(lo=0, hi=6)
        self.assertTrue(ask('C', 'world.zero', states, align='min', offset=1e-9, size=6-1e-9)['all17'])
        self.assertFalse(ask('A', 0, states, align='min', offset=1.1e-9, size=6-1e-9)['all17'])
        self.assertFalse(ask('B', '-S', states, align='min', size=6+2e-9)['all17'])
        del states['x_p29']
        with self.assertRaises(ValueError):
            ask('C', 'frame.min', states)


if __name__ == '__main__':
    unittest.main()
