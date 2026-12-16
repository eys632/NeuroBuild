"""Synthetic byte-preservation, grammar, and all-or-nothing checks."""
from itertools import permutations
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from quote12b import transform


NAMES = ('U', 'v', 'S')


def packet(base='"S"', align='"min"', offset='0', size='3'):
    return '{"base":%s,"align":%s,"offset":%s,"size":%s}' % (base, align, offset, size)


class Quote(unittest.TestCase):
    def verify(self, text, arm, expected, status):
        result = transform(text, arm, NAMES)
        self.assertEqual(status, result['status'], (text, result))
        self.assertEqual(result['body'], expected)
        positions = result['insertions']
        self.assertEqual(positions, sorted(set(positions)))
        self.assertEqual(bool(positions), status == 'quoted')
        self.assertEqual(len(positions) % 2, 0)
        raw = text.encode('utf-8')
        output = expected.encode('utf-8')
        self.assertEqual(len(output), len(raw)+len(positions))
        restored = bytearray(output)
        for j, offset in reversed(list(enumerate(positions))):
            self.assertTrue(0 <= offset <= len(raw))
            self.assertEqual(restored.pop(offset+j), 34)
        self.assertEqual(bytes(restored), raw)
        return positions

    def reject(self, text, arm='A'):
        self.verify(text, arm, text, 'rejected')

    def test_valid_json_never_rewritten(self):
        for arm in 'ABC':
            for raw in (packet(offset='"@S + U/2"', size='"v"'),
                        packet('"frame.min"', '"center"', '-1.250E+1', '"@v"'),
                        packet('"nonexistent"', '"wrong"', '"1,2"', '-3'),
                        '{"label":"}, {, \\"x\\"", "more":[{},1]}', 'null', '123', '[]'):
                self.verify(raw, arm, raw, 'unchanged')

    def test_single_and_equivalent_expressions(self):
        for arm in 'ABC':
            base = '"frame.center"' if arm == 'C' else '"S+U/2"'
            for expression in ('U', '@U', '(-@S + 2 * v)/3', '+v', '3-1', 'U/2+U/2',
                               'cos(0)*sin(90)*@U', '-(v+S)', '2e-1+v', 'S-S+@v'):
                self.verify(packet(base, offset=expression), arm,
                            packet(base, offset='"'+expression+'"'), 'quoted')

    def test_permutations_multiple_omissions_preserve_spacing(self):
        for arm in 'ABC':
            values = dict(align='"max"', offset='- ( @U / 2 )', size='v+1',
                          base='"world.zero"' if arm == 'C' else '@S')
            for order in permutations(values):
                def build(quoted):
                    fields = []
                    for k in order:
                        v = values[k]
                        if quoted and not v.startswith('"'):
                            v = '"'+v+'"'
                        fields.append('"'+k+'" \t:  '+v+'  \r\n')
                    return ' {\n'+', '.join(fields)+'}\n'
                positions = self.verify(build(False), arm, build(True), 'quoted')
                self.assertEqual(len(positions), 4 if arm == 'C' else 6)

    def test_original_byte_indices_with_escapes_and_utf8(self):
        # A non-ASCII whitespace in an already quoted scalar occupies three bytes.
        raw = packet('"U\u2003+1"', '"m\\u0069n"', ' -@S  ', ' 1.2000e-03 ')
        expected = raw.replace('-@S', '"-@S"')
        pos = self.verify(raw, 'B', expected, 'quoted')
        index = raw.encode().index(b'-@S')
        self.assertEqual(pos, [index, index+3])
        self.assertNotEqual(pos[0], raw.index('-@S'))

    def test_unquoted_labels_and_mixed_invalid_scalars(self):
        for text in (packet('S'), packet('frame.min', offset='U'), packet('"frame.mid"', size='U'),
                     packet('"frame.max"', 'center', size='U'), packet('"frame.max"', '"MAX"', size='U')):
            self.reject(text, 'C')
        for bad in ('@Q', '1+unknown', '"@Q"', '"v, S"', '"v,\\"size\\":5"', '"@slotbase"',
                    'S+v U', 'U+', 'v /', 'U**2', '@@U', 'U:2', 'v "x"', 'v,1', '"v" + 4',
                    'sin(U,v)', 'sin()', 'null', 'false', '[]', '{"x":"v,1"}', '\'U\'',
                    'NaN', 'Infinity', '-Infinity', '1e309', '1000001', '"1e500"', '01', '.2', '1.',
                    'U'+'+1'*17, 'v'+' '*200+'+1', '('*20+'U'+')'*20, 'U\t+v', '',
                    'open("file")', '__import__("os")', 'x[0]', 'v; U', '1 # comment'):
            with self.subTest(bad=bad):
                self.reject(packet('S', offset='-v', size=bad))

    def test_duplicate_nested_ambiguous_or_partial_bodies(self):
        raw = packet(offset='v')
        for text in ('설명 '+raw, raw+' 설명', raw+raw, '['+raw+']', raw[:-1], raw[:-1]+',}',
                     raw.replace(',"size"', ' "size"'), raw.replace(':v', ':"v'), raw.replace(':v', ':v"'),
                     raw.replace('"offset"', 'offset'), raw.replace('"size":3', '"bad":3'),
                     raw.replace('"size":3', '"b\\u0061se":3'), raw[:-1]+',"size":3}',
                     packet()[:-1]+',"align":"max"}', '~~~json\n'+raw+'\n~~~', ' '*24577+raw):
            with self.subTest(text=text[:60]):
                self.reject(text)

    def test_exact_limits_and_no_calculation(self):
        value = '@U'+'+0'*16
        raw = packet('U', offset=value, size='1/0')
        expected = packet('"U"', offset='"'+value+'"', size='"1/0"')
        # The later numerical pass handles domain errors, never this transformation.
        self.verify(raw, 'B', expected, 'quoted')
        padding = ' '*(24576-len(expected.encode()))
        self.verify(padding+raw, 'B', padding+expected, 'quoted')
        self.reject(' '+padding+raw, 'B')


if __name__ == '__main__':
    unittest.main()
