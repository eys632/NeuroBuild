"""Only string and audit checks on the host. Run space_checks separately on the isolated guest."""
import json
import unittest
from . import space
from .protocol import LAB, digest, read, vm
from experiments.root_cause_11 import minimal


class SpaceTests(unittest.TestCase):
    def test_link_is_scoped(self):
        before=minimal.wrap
        src='# reserved source\nvalue=1'
        with self.assertRaises(ValueError):
            with space.linked():
                self.assertEqual(minimal.wrap(src),space.wrap(src))
                self.assertIn('\ns=Scene(model)\n'+src+'\n_space18.finalize()',minimal.wrap(src))
                self.assertLess(len(minimal.wrap(src).encode())+16384,vm.MAX_CODE)
                raise ValueError()
        self.assertIs(minimal.wrap,before)
        self.assertNotIn('_Space18',before(src))

    def test_proposal_is_not_invocation(self):
        source='space.solve([])'
        tok=dict(source=digest(source.encode()),link=space.LINK_SHA,seq=1)
        report=space.audit(source)
        self.assertTrue(report['proposed'])
        self.assertFalse(report['used'])
        log='\n'.join('NB18|'+json.dumps(dict(tok,state=s)) for s in ['invoked','accepted'])
        self.assertFalse(space.audit(source,dict(stdout=log))['accepted'])
        log+='\nNB18|'+json.dumps(dict(tok,state='closed'))
        self.assertTrue(space.audit(source,dict(stdout=log))['accepted'])
        self.assertFalse(space.audit(source+' ',dict(stdout=log))['accepted'])
        self.assertFalse(space.audit(source,dict(stdout=log+'\nNB18|{' ))['accepted'])

    def test_recorded_guest_witnesses(self):
        folders=[p for p in sorted((LAB/'space').glob('*/summary.json'))
                 if read(p)['link_sha256']==space.LINK_SHA]
        if not folders:self.skipTest('Run the isolated space_checks module for local evidence')
        root=folders[-1].parent
        items=read(folders[-1])['results']
        self.assertEqual(len(items),17)
        for key,rec in items.items():
            record=root/(key+'.json')
            self.assertEqual(digest(record.read_bytes()),rec['record'])
            log=read(record)
            if 'expected_refusal'in rec:
                self.assertEqual(rec['status'],'failed')
                self.assertTrue(log['telemetry']['rejected'])
                self.assertFalse(log['telemetry']['accepted'])
            else:
                self.assertEqual(rec['status'],'succeeded')
                self.assertEqual(log['job']['verification']['status'],'passed')
                self.assertEqual(digest((root/(key+'.ifc')).read_bytes()),rec['output_sha256'])
                if key.startswith('design-'):
                    self.assertTrue(log['telemetry']['accepted'])
                if key.startswith('reopen-'):
                    self.assertEqual(log['input_sha256'],rec['output_sha256'])
                    self.assertEqual(items[key.replace('reopen','design')]['output_sha256'],rec['output_sha256'])
