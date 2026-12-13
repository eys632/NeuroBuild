"""Unit tests on artificial fact references only. No model invocation or archived labels."""
from collections import Counter
from copy import deepcopy
from unittest import TestCase
from . import format_study as f


def packet():
    return dict(parts={'Q0':'a','Q1':'b'},facts={
        'F0':dict(measure='scope',value={}),
        'F1':dict(measure='mesh',value={}),
        'F2':dict(measure='positive volume intersection',value=[]),
        'F3':dict(measure='combined footprint and sections',value={})},selection=[])


def response():
    return dict(role='none',action='finish',checks=[
        dict(part='Q0',refs=['F3'],finding='supported'),dict(part='Q1',refs=['F0'],finding='supported')],
        evidence='supported',probe=dict(part='',observation='',impact=''))


class FormatTests(TestCase):
    def test_order_and_instruction_only(self):
        bodies=[f.form(packet(),k) for k in f.CELLS]
        source=bodies[0]
        for b,cell in zip(bodies,f.CELLS):
            self.assertEqual(b['format'],source['format'])
            self.assertEqual(b['options'],source['options'])
            self.assertEqual(b['messages'][1],source['messages'][1])
            self.assertEqual(list(b['format']['properties'])[0 if cell.endswith('_first') else -1],'action')
            self.assertNotIn('choose your action last',b['messages'][0]['content'].lower())
        self.assertEqual(len({f.fingerprint(b) for b in bodies}),4)
        for i in range(4):
            self.assertEqual(Counter(row[i] for row in f.ROWS),Counter(range(4)))

    def test_bound_and_adverse_evidence(self):
        truth=dict(met=True,witnesses=['F3'],role='none',method='measured_geometry')
        p=packet()
        ok=response()
        self.assertEqual(f.evidence(ok,p,truth),[])
        short=deepcopy(ok)
        short['checks'].pop()
        self.assertIn('omission or duplicate',f.evidence(short,p,truth))
        bad=dict(truth,met=False,witnesses=['F2'])
        self.assertIn('no conflict anchored to discrepancy',f.evidence(ok,p,bad))
        ok['checks'][0].update(finding='conflict',refs=['F2'])
        self.assertEqual(f.evidence(ok,p,bad),[])
        ok['checks'][0]['refs']=['F17']
        self.assertEqual(f.evidence(ok,p,bad),['format'])

    def test_schema_and_length(self):
        schema=f.form(packet(),'a_first')['format']
        self.assertTrue(f.check_form(response(),schema))
        for v in (None,{},dict(response(),action='okay'),dict(response(),evidence='1'*261),dict(response(),extra=1)):
            self.assertFalse(f.check_form(v,schema))
        self.assertEqual(f.control(dict(parsed=None),None,None,None)['effective'],'hold')

    def test_pairs_and_zero_denominator(self):
        self.assertEqual([f.pair_result(a,b) for a in ('finish','hold') for b in ('finish','invalid')],
                         ['both','right_only','wrong_only','neither'])
        self.assertIsNone(f.totals([dict(raw='hold')],[],'raw')['wrong_among_finished'])

    def test_table_includes_truncated_response(self):
        p=packet()
        rows=[]
        for i,cell in enumerate(f.CELLS):
            rec=dict(body=f.form(p,cell),system=dict(reason='format failure',effective='hold'),
                     duration_ms=1,stats=dict(done_reason='length'))
            for met in (True,False):
                t=dict(number=1,case=0,met=met,mesh=str(met),ifc='i',method='m',witnesses=[])
                rows.append(f.trial(i*2+int(met),dict(sample='s',cell=cell,prompt='p'),rec,t,p))
        pairs=f.paired(rows)
        stats=f.summarize(rows,pairs)
        self.assertEqual((stats['cut'],stats['invalid_pairs'],stats['raw']['pairs']['neither']),(8,4,4))
        self.assertIn('계산 불가',f.render(dict.fromkeys((*f.CELLS,'all'),stats),pairs).decode())
