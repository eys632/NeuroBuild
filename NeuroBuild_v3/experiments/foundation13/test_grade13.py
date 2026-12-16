"""Small synthetic scalar fixtures, independent of the study assignments."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grade13


def packet(base='world.zero', align='min', offset=-10):
    return json.dumps(dict(base=base, align=align, offset=offset))


def fixture():
    return {key: dict(inputs=dict(S=-20, L=41, U=12, K=24, V=7), lo=-10, hi=14)
            for key in ['start', *map(str, range(16))]}


class Grade(unittest.TestCase):
    def test_all_choices_and_menu_gates(self):
        for base, b in [('world.zero', 0), ('frame.min', -20), ('frame.center', .5),
                        ('frame.max', 21), ('frame.joint', -8)]:
            for align, d in [('min', 0), ('center', 12), ('max', 24), ('joint', 7)]:
                for arm in 'ABCD':
                    text = packet(base, align, d-b-10)
                    result = grade13.grade(text, arm, 'Y', fixture())
                    valid = (base != 'frame.joint' or arm in 'BD') and (align != 'joint' or arm in 'CD')
                    for key in ('initial', 'format_ok', 'available', 'final'):
                        self.assertEqual(result[key], valid, (arm, text, key))
                    if valid:
                        cell = result['states']['start']
                        self.assertEqual((cell['base'], cell['align'], cell['size'], cell['offset']),
                                         (b, align, 24, d-b-10))

    def test_compile_once_each_and_keep_edit_order(self):
        states = fixture()
        for key, name, value, lo, hi in [('0', 'S', 10, 20, 44), ('1', 'U', 13, -9, 15),
                                          ('2', 'K', 25, -10, 15), ('3', 'V', 8, -11, 13)]:
            states[key]['inputs'][name] = value
            states[key].update(lo=lo, hi=hi)
        for arm, request in [('A', packet('frame.min', 'min', '@U-V+5')),
                             ('B', packet('frame.joint', 'center', 'K/2-V+5')),
                             ('C', packet('frame.max', 'joint', 'U-@L+5')),
                             ('D', packet('frame.joint', 'joint', 5))]:
            axis = grade13.axis10
            with patch.object(axis, 'compile_axis', wraps=axis.compile_axis) as compile_one:
                result = grade13.grade(request, arm, 'X', states)
                compile_one.assert_called_once()
                self.assertTrue(result['final'])
                self.assertEqual(list(result['states']), list(states))
                self.assertIsNone(result['first'])
        fixed = grade13.grade(packet(), 'D', 'X', states)
        self.assertTrue(fixed['initial'] and fixed['available'])
        self.assertFalse(fixed['final'])
        self.assertEqual(fixed['first'], '0')
        self.assertTrue(fixed['states']['15']['ok'])

    def test_independent_bounds_and_absolute_tolerance(self):
        for key in ('lo', 'hi'):
            states = fixture()
            states['15'][key] += 5e-10
            self.assertTrue(grade13.grade(packet(), 'C', 'Z', states)['final'])
            states['15'][key] += 2e-9
            verdict = grade13.grade(packet(), 'C', 'Z', states)
            self.assertEqual((verdict['first'], verdict['reason']), ('15', key))

    def test_domain_failure_after_valid_start_and_restore(self):
        states = fixture()
        states['11']['inputs']['U'] = 13
        result = grade13.grade(packet(offset='-10 + 0/(13-U)'), 'B', 'Z', states)
        self.assertTrue(result['format_ok'] and result['initial'])
        self.assertFalse(result['available'] or result['final'])
        self.assertEqual(result['first'], '11')
        self.assertIn('division by zero', result['reason'])
        self.assertTrue(result['states']['12']['ok'])
        for value in ('1000000+1-1000000', 999990, '1e6*K/K'):
            self.assertFalse(grade13.grade(packet(offset=value), 'A', 'X', fixture())['available'])

    def test_invalid_schema_and_restricted_grammar(self):
        bad = [None, False, {}, [], '', 'v', '@unknown', '@offset', '@base', '@tmpG0',
               'distance+2', '@target', 'K/2+@tmpG0', 'K; 1', 'pow(K,2)', '1e309',
               1000001, float('nan'), float('inf'), '\ud800', 'U'+' '*200,
               'K'+'+1'*17, '('*17+'K'+')'*17, '+'.join(['((K))']*14)]
        texts = [packet(offset=x) for x in bad]
        texts += ['{}', '[]', packet()[:-1], packet()+'!', packet(align=[]), packet(base=1),
                  packet()[:-1]+',"size":24}', packet()[:-1]+',"offse\\u0074":3}',
                  '['*2000+']'*2000, packet().replace('-10', '1e999')]
        for text in texts:
            verdict = grade13.grade(text, 'D', 'X', fixture())
            self.assertFalse(verdict['format_ok'] or verdict['available'] or verdict['final'], text)
            self.assertEqual(len(verdict['states']), 17)

    def test_exact_limits_and_assignment(self):
        for value in ['-10'+' '*197, 'S/2'+'+0'*15, '('*16+'10'+')'*16,
                      'cos(0)*-10*sin(90)', '@S']:
            raw = packet(offset=value)
            text = ' '*(24576-len(raw))+raw
            self.assertTrue(grade13.grade(text, 'D', 'Z', fixture())['format_ok'])
            self.assertFalse(grade13.grade(' '+text, 'D', 'Z', fixture())['format_ok'])
        states = fixture()
        states['8']['inputs']['V'] = 24
        for bad in [states, {}, dict(reversed(fixture().items()))]:
            with self.assertRaises(ValueError):
                grade13.grade(packet(), 'B', 'Y', bad)


if __name__ == '__main__':
    unittest.main()
