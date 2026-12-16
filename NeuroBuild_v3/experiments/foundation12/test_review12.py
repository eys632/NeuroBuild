"""In-memory fixtures only. No model, host or historical run access."""
from base64 import b64encode
from hashlib import sha256
import json
import unittest

import review12


MARKER = '</script><script>alert(17)</script>@CODE@'


def encode(o):
    return json.dumps(o, ensure_ascii=False).encode()


def fixture():
    files, pins = {}, {}

    def freeze(path, obj):
        files['frozen/'+path] = raw = encode(obj)
        pins[path] = sha256(raw).hexdigest()
        return pins[path]

    slots = review12.schedule()
    freeze('assignments.json', slots)
    rows, public, truth = [], {}, {}
    for i, slot in enumerate(slots):
        family, intent = str(slot['family']), slot['intent']
        quote = '공통 문장. 조건 '+intent+'. 같은 내용.'
        public[family+intent] = dict(quote=quote)
        truth.setdefault(family, {})[intent] = {
            k: dict(lo=1, hi=2, inputs={'M': 20, 'N': 5, 'S': 0}) for k in review12.ORDER}
        req = freeze(f'{i+2:03d}.json', dict(messages=[{}, dict(content=quote)]))
        raw = encode(dict(message=dict(content=MARKER+str(i))))
        files[f'live/journal/main/{i:03d}.response'] = raw
        good = slot['arm'] != 'B' and (intent == 'a' or slot['seed'] == 101)
        states = {k: dict(lo=1 if good else None, hi=2 if good else None,
                          base=0 if good else None, ok=good) for k in review12.ORDER}
        rows.append(dict(**slot, request_sha=req, response_sha=sha256(raw).hexdigest(),
                         states=states, format_ok=good, initial=good, final=good, moved=good,
                         all17=good, first=None if good else 'start', reason=None if good else 'mock',
                         envelope='ok'))
    freeze('public.json', public)
    freeze('truth.json', truth)
    files['frozen/freeze.json'] = raw = encode(dict(files=pins))
    seal = sha256(raw).hexdigest()
    files['seal.sha256'] = seal.encode()
    arms = {}
    for arm in 'ABC':
        n = 0 if arm == 'B' else 24
        p = 0 if arm == 'B' else 6
        arms[arm] = dict(format_ok=n, initial=n, final=n, moved=n, all17=n, pairs=p, pairs17=p)
    files['primary.json'] = files['replay.json'] = encode(dict(seal=seal, rows=rows, summary=dict(arms=arms)))
    return files


class Viewer(unittest.TestCase):
    def test_inert_contents_and_verified_program(self):
        data = review12.collect(fixture().__getitem__)
        html = review12.render(data)
        self.assertNotIn(MARKER, html)
        self.assertEqual(html.count('</script>'), 2)
        payload = html.split('type="application/json">')[1].split('</script>')[0]
        loaded = json.loads(payload)
        self.assertEqual(loaded['records']['f1-a-101-A']['body'], MARKER+'0')
        self.assertEqual(len(loaded['records']), 108)
        self.assertEqual(len(loaded['order']), 17)
        program = html.split('<script>')[1].split('</script>')[0]
        digest = b64encode(sha256(program.encode()).digest()).decode()
        self.assertIn("default-src 'none'; script-src 'sha256-"+digest+"'", html)
        self.assertNotIn('innerHTML', program)
        self.assertNotIn('fetch(', program)

    def test_changed_evidence(self):
        files = fixture()
        for name in ('primary.json', 'replay.json', 'seal.sha256', 'frozen/007.json',
                     'frozen/truth.json', 'frozen/public.json', 'frozen/assignments.json',
                     'live/journal/main/107.response'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                review12.collect({**files, name: files[name]+b'!' }.__getitem__)

    def test_inconsistent_grade_even_if_replayed(self):
        for field in ('states', 'final', 'pairs'):
            files = fixture()
            d = json.loads(files['primary.json'])
            if field == 'states':
                del d['rows'][0]['states']['x_p29']
            elif field == 'final':
                d['rows'][0]['final'] = False
            else:
                d['summary']['arms']['C']['pairs'] += 1
            files['primary.json'] = files['replay.json'] = encode(d)
            with self.subTest(field=field), self.assertRaises(ValueError):
                review12.collect(files.__getitem__)
