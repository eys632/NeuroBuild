"""Full control flow without any network, CAD, or synthetic model answers."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from compat09 import LAB
import collector09
import plan09
import session09
from summary09 import summary,usage


class Integrated(unittest.TestCase):
    def test_closed_by_default(self):
        now = datetime.now(timezone.utc)
        options = dict(start=(now-timedelta(minutes=1)).isoformat(),end=(now+timedelta(minutes=1)).isoformat())
        self.assertFalse(session09.within(options))
        self.assertTrue(session09.within(dict(options,exclusive_confirmed=True)))
        with patch.object(session09.live09,'launch',side_effect=AssertionError('server')):
            with self.assertRaises(ValueError):
                session09.collect(options)
            with self.assertRaises(ValueError):
                session09.evaluate('primary',options)

    def test_all_failures_and_no_resend(self):
        manifest = plan09.static_manifest()
        freeze = {k:'test-only' for k in collector09._REQUIRED}
        root = LAB/'collector-tests'
        root.mkdir(parents=True,exist_ok=True)
        def offline(raw):
            return dict(phase='connect',error='ConnectionRefusedError'),b''
        with tempfile.TemporaryDirectory(dir=root) as tmp,patch('socket.socket',side_effect=AssertionError('network')):
            path = Path(tmp)
            with patch.object(collector09,'_RUNS',path.relative_to(collector09._SOURCE).parts):
                options = ('offline',freeze,plan09.keys())
                with collector09.Collector(*options,guard=lambda:True,create=True,exchange=offline) as writer:
                    for _ in plan09.traverse(writer,manifest):
                        pass
                    self.assertEqual(writer.summary()['calls'],324)
                records,items = {},[]
                with collector09.Collector(*options) as reader:
                    for block,group in plan09.traverse(reader,manifest):
                        records.update({block['key']+'-'+r:x for r,x in group.items()})
                        for sub in plan09.documents(block,group):
                            items.append(session09._row(path,block,sub))
                self.assertEqual(usage(records)['total']['stages']['skipped'],72)
                self.assertEqual(usage(records)['total']['connect_failed'],324)
                self.assertEqual(summary(items)['new']['arms']['B']['checks']['invalid_unreached'],48)
                self.assertEqual(len(items),288)
                self.assertTrue(all(not x['success'] and not x['cad_seconds'] for x in items))


if __name__=='__main__':
    unittest.main()
