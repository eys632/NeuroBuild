"""Synthetic offsets. No application data, evaluations or task identifiers."""
from itertools import permutations
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from quote13 import transform


def packet(value, base='"frame.min"', align='"min"'):
    return '{"base":%s, "align":%s, "offset":%s}' % (base, align, value)


class Quote(unittest.TestCase):
    def check(self, text, arm, status, value=None):
        result = transform(text, arm)
        self.assertEqual(status, result['status'], (text[:200], arm, result['reason']))
        if value is None:
            self.assertEqual(result['body'], text)
            self.assertEqual(result['insertions'], [])
            return
        raw = text.encode()
        start = raw.index(value.encode())
        end = start+len(value.encode())
        self.assertEqual(result['insertions'], [start, end])
        self.assertEqual(result['body'].encode(), raw[:start]+b'"'+raw[start:end]+b'"'+raw[end:])

    def test_json_preserved_even_for_schema_errors(self):
        for arm in 'ABCD':
            for text in [packet('-0.10e-2'), packet('"bad"'), packet('null'), packet('[]'),
                         '["U"]', '{}', packet('0', '"not.base"', '"other"')]:
                self.check(text, arm, 'unchanged')

    def test_order_spacing_and_utf8_boundaries(self):
        expr = '(-@V +\u2003K/2) + 1'
        fields = ('"base": "frame.min"', '"align": "m\\u0069n"', '"offse\\u0074":  '+expr+'  \t')
        for order in permutations(fields):
            for arm in 'ABCD':
                self.check('\r\n{'+',\n'.join(order)+'} ', arm, 'quoted', expr)

    def test_labels_and_identical_scalar_grammar(self):
        for arm in 'ABCD':
            for expr in ['S', 'L', 'U', 'K', 'V', '1/0', '-@S', 'sin(90) + cos(5)', 'K'+'+1'*16]:
                self.check(packet(expr), arm, 'quoted', expr)
            for base in ('"frame.joint"', '"frame.center"'):
                for align in ('"joint"', '"max"'):
                    ok = ('joint' not in base or arm in 'BD') and ('joint' not in align or arm in 'CD')
                    self.check(packet('V', base, align), arm, 'quoted' if ok else 'rejected', 'V' if ok else None)

    def test_reject_mixed_missing_malformed_or_ambiguous(self):
        raw = packet('U')
        for text in [raw[:-1], raw+raw, raw+'!', '설명 '+raw, raw[:-1]+',}', raw[:-1]+',"size":5}',
                     raw[:-1]+',"base":"world.zero"}', raw.replace('align', 'b\\u0061se'),
                     packet('U', 'frame.max'), packet('U', align='joint'), packet('U', '"frame.mid"')]:
            self.check(text, 'D', 'rejected')
        for bad in ['01', '.5', '+2', '1.', 'unknown', 'U*', 'U + @bad', 'U / V,1', '1:2',
                    'U+1e309', '@base', '1 # note', 'U**2', 'U "S"', 'U\\', 'U\t+V', '',
                    'V'+' '*200+'+1', 'K'+'+1'*17, 'K+(1,2)', 'NaN', '1e309', 'Infinity']:
            self.check(packet(bad), 'B', 'rejected')

    def test_quote_bytes_count_toward_limit(self):
        text = packet('S+1')
        raw = ' '*(24574-len(text))+text
        self.check(raw, 'A', 'quoted', 'S+1')
        self.check(' '+raw, 'A', 'rejected')


if __name__ == '__main__':
    unittest.main()
