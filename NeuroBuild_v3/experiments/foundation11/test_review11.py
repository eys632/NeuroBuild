"""All evidence here is synthetic and in memory."""
from base64 import b64encode
from hashlib import sha256
from itertools import product
import json
import unittest

import review11


INJECTION = '</script><script>alert("노출")</script>@HASH@'


def encode(obj):
    return json.dumps(obj, ensure_ascii=False).encode()


def fixtures():
    files, pins, slots, rows = {}, {}, [], []
    for j, (f, i, seed, arm) in enumerate(product(range(1, 7), "ab", [101, 202, 303], "ABCD")):
        slot = dict(family=f, intent=i, seed=seed, arm=arm, axis="X")
        slots.append(slot)
        raw = encode(dict(message=dict(content=INJECTION+str(j))))
        files[f"live/journal/main/{j:03d}.response"] = raw
        request_sha = sha256(encode(slot)).hexdigest()
        pins[f"{j+2:03d}.json"] = request_sha
        rows.append(dict(**slot, request_sha=request_sha, response_sha=sha256(raw).hexdigest(),
                         states={}, format_ok=False, final=False, first="start", reason="mock",
                         envelope="ok"))
    for name, obj in [("public.json", {}), ("truth.json", {}), ("assignments.json", slots)]:
        raw = encode(obj)
        pins[name] = sha256(raw).hexdigest()
        files["frozen/"+name] = raw
    raw = files["frozen/freeze.json"] = encode(dict(files=pins))
    seal = sha256(raw).hexdigest()
    files["seal.sha256"] = seal.encode()
    files["primary.json"] = files["replay.json"] = encode(dict(seal=seal, rows=rows, summary={}))
    return files


class Viewer(unittest.TestCase):
    def test_escape_and_script_integrity(self):
        data = review11.collect(fixtures().__getitem__)
        html = review11.render(data)
        self.assertNotIn(INJECTION, html)
        self.assertEqual(html.count("</script>"), 2)
        payload = html.split('type="application/json">')[1].split("</script>")[0]
        self.assertEqual(json.loads(payload)["records"]["6b-303-D"]["body"], INJECTION+"143")
        script = html.split("<script>")[1].split("</script>")[0]
        digest = b64encode(sha256(script.encode()).digest()).decode()
        self.assertIn("default-src 'none'; script-src 'sha256-"+digest+"'", html)
        self.assertNotIn("innerHTML", script)

    def test_reject_drift(self):
        for key in ("primary.json", "replay.json", "seal.sha256", "frozen/truth.json",
                    "frozen/public.json", "frozen/assignments.json", "live/journal/main/047.response"):
            with self.subTest(key=key):
                files = fixtures()
                files[key] += b"X"
                with self.assertRaises(ValueError):
                    review11.collect(files.__getitem__)
