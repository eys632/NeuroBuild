"""Synthetic transaction, rendering and paired-bound tests. No network or prior answers."""
import unittest

from offline09b import MODEL, PUBLIC, NAMES, DIMS, encode, parse, public_fields, render, receipt, sha
from summary09b import bounds, possibility
from vocabulary09b import evaluate


class OfflineTests(unittest.TestCase):
    def test_render_preserves_wire_without_expressions(self):
        u = '보강판의 중심' + PUBLIC + '{"t":5}' + NAMES + 'o'
        opts = dict(temperature=.2, top_p=.9, num_ctx=16384, num_predict=2048, seed=202)
        br = dict(model=MODEL, messages=[dict(role='system',content='BR'),dict(role='user',content=u)],
                  options=opts, stream=False, keep_alive='15m', think=False)
        args = public_fields(br, 202, sha(b'BR'))
        self.assertEqual(args, ('보강판의 중심', ('t',), ('o',)))
        answer = {'definitions': {'d': {'from':'원점','to':'보강판 중심','axis':'+X','unit':'mm'}},
                  'expressions': {'d': 't*6543'}}
        result = evaluate(*args, encode(answer).decode())
        raw = render(br, 'G2', result['dims'])
        self.assertNotIn(b'6543', raw)
        self.assertEqual(parse(raw)['messages'], [dict(role='system', content='G2'),
                          dict(role='user',content=u+DIMS+'d = 원점 기준 보강판 중심, +X, mm')])
        self.assertEqual(br['messages'][1]['content'], u)
        with self.assertRaises(ValueError):
            public_fields(br, 101, sha(b'BR'))
        with self.assertRaises(ValueError):
            render(br, 'G2'*9000, result['dims'])

    def test_receipt_link(self):
        raw = encode(dict(done=True, done_reason='stop', model=MODEL,
                          message=dict(role='assistant', content='  고정\n')))
        head = dict(status=200, phase='receive', key='k', request=sha(b'test'), response_sha=sha(raw))
        wire = encode(dict(head, header_sha=sha(encode(head))))+b'\n'+raw
        slot = dict(key='k', request=head['request'], receipt=sha(wire))
        self.assertEqual(receipt(wire, slot)[0], '  고정\n')
        for altered in (dict(slot, key='k2'), dict(slot, receipt=sha(b'x')), dict(slot, request=sha(b'x'))):
            with self.assertRaises(ValueError):
                receipt(wire, altered)
        with self.assertRaises(ValueError):
            receipt(wire+b' ', dict(slot, receipt=sha(wire+b' ')))

    def test_no_attempted_rescue(self):
        self.assertFalse(possibility(dict(BG='sent', B='False'), 'retained'))
        self.assertFalse(possibility(dict(BG='skipped', B='False'), 'hold'))
        with self.assertRaises(ValueError):
            possibility(dict(BG='sent', B='False'), 'new')
        with self.assertRaises(ValueError):
            possibility(dict(BG='skipped', B='True'), 'new')

    def test_bounds_require_both(self):
        rows, decisions = [], []
        for cohort in ('new','old'):
            for group in range(6):
                for seed in ('101','202','303'):
                    for side in 'ab':
                        n = len(rows)+1
                        allow = group==0 and (side=='a' or seed=='101')
                        prior = group==0 and side=='b' and seed=='202'
                        rows.append(dict(cohort=cohort, group=str(group), seed=seed, side=side,
                                         A='False', B=str(prior), BG='skipped' if allow else 'sent',
                                         BG_slot=str(n), BG_key=str(n)))
                        decisions.append(dict(slot=n, key=str(n), decision='new' if allow else 'retained'))
        totals, groups, _ = bounds(rows, decisions)
        self.assertEqual(totals[0]['upper_side'], 5)
        self.assertEqual(totals[0]['upper_both'], 2)
        self.assertEqual(totals[0]['upper_any'], 1)
        self.assertEqual(totals[0]['upper_every'], 0)
        self.assertEqual(groups[0]['upper_seeds'], '101|202')
        with self.assertRaises(ValueError):
            bounds(rows, decisions[::-1])


if __name__ == '__main__':
    unittest.main()
