"""Entirely in-memory fixtures. No archived or live input required."""
from hashlib import sha256
from itertools import product
import json
import unittest
from unittest.mock import patch

import archive_reader as reader


def encode(data):
    return json.dumps(data, separators=(',', ':'), ensure_ascii=False).encode()


def digest(raw):
    return sha256(raw).hexdigest()


def journal(files, lane, events):
    lines = [encode(e) + b'\n' for e in events]
    chain = b''
    for line in lines:
        chain += digest(chain[-65:] + line).encode() + b'\n'
    files[f'live/journal/{lane}/events.jsonl'] = b''.join(lines)
    files[f'live/anchor/{lane}/heads.sha256'] = chain


def fixture():
    slots = [dict(key=f'f{f}-{i}-{s}-{a}', family=f, intent=i, seed=s, arm=a, axis='x')
             for f, i, s, a in product(range(1, 7), 'ab', (101, 202, 303), 'ABC')]
    order = ['preload-p02', 'pilot-p02'] + [slot['key'] for slot in slots]
    frozen = {'assignments.json': encode(slots), 'public.json': b'{"input":1}', 'truth.json': b'{"goal":2}',
              'controls.json': b'{}', 'audit.json': b'{}'}
    frozen.update({f'{i:03}.json': encode(dict(model='fixture', index=i)) for i in range(110)})
    hashes = {k: digest(v) for k, v in frozen.items()}
    seal_bytes = encode(dict(run=reader.ORIGINAL.name, limits=dict(load=1, pilot=1, trial=108),
                             files=hashes, exploratory_sha=digest(b'{}'), order=order, environment=dict(model='fixture')))
    seal = digest(seal_bytes)
    files = {'frozen/' + k: v for k, v in frozen.items()}
    files.update({'origin11.json': b'{}', 'frozen/freeze.json': seal_bytes, 'seal.sha256': (seal + '\n').encode()})
    rows, proofs = [], {}
    for lane, start, keys in [('pilot', 0, order[:2]), ('main', 2, order[2:])]:
        plan = [[k, hashes[f'{start + i:03}.json']] for i, k in enumerate(keys)]
        events = [['study10-v1', 'live', lane, seal, plan]]
        for i, (key, req) in enumerate(plan):
            n = start + i
            msg = dict(role='assistant', content=f'  잘못된 {{ 식 {n} \n')
            reply = dict(model='fixture', done=True, done_reason='load')
            if n:
                reply.update(done_reason='stop', message=msg, prompt_eval_count=23, eval_count=7)
            if n == 109:
                reply['done_reason'] = 'length'
            wire = encode(reply)
            files[f'live/journal/{lane}/{i:03}.response'] = wire
            receipt = ['receipt', i, 'received', 200, digest(wire), n * 100_000]
            receipt_sha = digest(encode(receipt) + b'\n')
            events.extend([['reserve', i, key, req], receipt, ['confirm', i, receipt_sha, None]])
            if lane == 'main':
                rows.append(dict(**slots[i], request_sha=req, response_sha=digest(wire), tokens_in=23,
                                 tokens_out=7, latency_ms=n/10, envelope='ok' if n != 109 else 'truncated'))
            before = dict(posts=n, sample=dict(loaded=bool(n), runner=True))
            after = dict(posts=n+1, request_sha256=req, response_sha256=digest(wire), proof=dict(positive=1),
                         clock=dict(start=0, sent=1, headers=2, end=3), sample=dict(loaded=True, runner=True))
            files[f'live/service/{key}-before.json'] = encode(before)
            files[f'live/service/{key}-after.json'] = encode(after)
            proofs[key] = dict(receipt=receipt_sha, evidence=digest(encode(after)))
        journal(files, lane, events)
    files['live/gate.json'] = encode(dict(seal=seal, setup={k: proofs[k] for k in order[:2]}))
    files['live/proofs.json'] = encode(dict(seal=seal, proofs=proofs))
    files['live/service/released.json'] = encode(dict(returned=True, monitor_ok=True, pending=None, posts=110,
                                                      samples=1, pilot_sha256=proofs[order[1]]['evidence']))
    files['replay.json'] = files['primary.json'] = encode(dict(seal=seal, rows=rows, summary={}))
    return files, seal, digest(files['primary.json'])


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.files, self.seal, self.result = fixture()

    def read(self):
        with patch.multiple(reader, _read=self.files.__getitem__, SEAL=self.seal, RESULT=self.result):
            return reader.read_archive()

    def test_complete_bindings_no_transforms_or_setup_in_main(self):
        original = self.files.copy()
        main, truth, public, primary = self.read()
        self.assertEqual(len(main), 108)
        self.assertEqual(list(main), [r['key'] for r in primary['rows']])
        self.assertEqual((truth, public), ({'goal': 2}, {'input': 1}))
        first = next(iter(main.values()))
        self.assertEqual(first['text'], '  잘못된 { 식 2 \n')
        self.assertEqual(first['state'], 'confirmed')
        self.assertEqual(next(reversed(main.values()))['stage'], 'truncated')
        self.assertEqual(original, self.files)

    def test_tampered_pins_and_mismatched_evidence(self):
        for name in ('origin11.json', 'seal.sha256', 'frozen/004.json', 'frozen/truth.json', 'frozen/freeze.json',
                     'live/journal/main/001.response', 'live/anchor/main/heads.sha256', 'live/journal/pilot/000.response',
                     'live/service/pilot-p02-after.json', 'replay.json', 'primary.json'):
            with self.subTest(name=name), patch.dict(self.files, {name: self.files[name] + b' '}):
                with self.assertRaises(ValueError):
                    self.read()

    def test_rechaining_cannot_hide_a_reordered_or_unresolved_event(self):
        events = [json.loads(line) for line in self.files['live/journal/main/events.jsonl'].splitlines()]
        for index, event in [(1, events[4]), (2, ['receipt', 0, 'uncertain', None, None, None]),
                             (3, ['confirm', 0, '0'*64, None])]:
            with self.subTest(index=index):
                journal(self.files, 'main', [*events[:index], event, *events[index+1:]])
                with self.assertRaises(ValueError):
                    self.read()
        journal(self.files, 'main', events[:-1])
        with self.assertRaises(ValueError):
            self.read()

    def test_duplicate_or_swapped_result_even_with_matching_replay(self):
        doc = json.loads(self.files['primary.json'])
        doc['rows'][0] = doc['rows'][1]
        self.files['primary.json'] = self.files['replay.json'] = encode(doc)
        self.result = digest(encode(doc))
        with self.assertRaisesRegex(ValueError, 'mapping'):
            self.read()

    def test_duplicate_json_key_and_missing_wire(self):
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            reader._json(b'{"k": 1, "k": 2}')
        del self.files['live/journal/main/107.response']
        with self.assertRaises(KeyError):
            self.read()

    def test_directory_escape_rejected_before_open(self):
        with patch.object(reader.os, 'open', side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, 'outside study'):
                reader._read('../outside')


if __name__ == '__main__':
    unittest.main()
