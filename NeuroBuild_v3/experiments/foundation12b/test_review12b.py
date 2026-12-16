"""The public renderer must keep arbitrary response text inert."""
from base64 import b64encode
from hashlib import sha256
import json
import unittest

import review12b


class Review(unittest.TestCase):
    def test_text_and_script_boundaries(self):
        reply = '</script><script>throw 42</script>@@HASH@@\n"한글"'
        html = review12b.render({'raw': reply}).decode()
        body = html.split('id="data">')[1].split('</script>')[0]
        self.assertEqual(json.loads(body)['raw'], reply)
        self.assertNotIn(reply, html)
        self.assertEqual(html.count('</script>'), 2)
        script = html.split('<script>')[1].split('</script>')[0]
        pin = b64encode(sha256(script.encode()).digest()).decode()
        self.assertIn("default-src 'none'; script-src 'sha256-"+pin+"'",html)
        for forbidden in ('innerHTML', 'outerHTML', 'fetch(', 'eval(', 'document.write', 'XMLHttpRequest'):
            self.assertNotIn(forbidden, script)

    def test_reversible_csv(self):
        import csv
        import io
        text = '표현, "따옴표"\n다음 줄'
        raw = review12b.csv_bytes([{'raw': json.dumps(text,ensure_ascii=False)}])
        row, = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
        self.assertEqual(json.loads(row['raw']), text)
