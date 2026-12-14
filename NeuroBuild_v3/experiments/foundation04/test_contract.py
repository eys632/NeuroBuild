"""Non-CAD tests. Run with the project interpreter and -B."""
import json
import unittest
from copy import deepcopy

from language import Problem,FORMATS,bind,parse,emit,inspect_values
from spec import EXAMPLE
from reference import rows
from tasks import TASKS
from criteria import boundaries,sequence,allowed
from reading import score,READ
import freeze


class Contract(unittest.TestCase):
    def test_round_trip_and_wrapper(self):
        for k,t in TASKS.items():
            source=rows(k)
            for fmt in FORMATS:
                doc=parse(fmt," \n```data\n"+emit(fmt,source)+"\n``` \n")
                self.assertEqual(bind(doc,t['inputs'],t['outputs']),source)

    def test_duplicate_unknown_and_nesting(self):
        for fmt,raw in [('F1','[["o",["import","os"]]]'),('F2','[{"id":"o","id":"v","op":"cos","angle":2}]'),
                        ('F2','[{"id":"v","op":"sin","argument":2}]'),('F3','a = t + (t / 2)'),
                        ('F3','o = t + 1 # '),('F3','o = read("file")'),('F1','['*1400+']'*1400),
                        ('F3','x = 2 ** 3'),('F3','x = t - -t'),('F3','x = 2 / 2\n'*65)]:
            with self.assertRaises(Problem):
                parse(fmt,raw)

    def test_dangerous_values(self):
        for v in [True,float('nan'),float('inf'),-1000001,['/',3,2],{},None,'@u','@__missing__']:
            doc=deepcopy(EXAMPLE)
            doc[0][1][2]=v
            with self.assertRaises(Problem):
                bind(doc,dict(t=100),['v'])
        for op,x,y in [('/',1,0),('*',1e6,10)]:
            with self.assertRaises(Problem):
                inspect_values([['x',[op,x,y]]],{})

    def test_reorder_only(self):
        for fmt in FORMATS:
            doc=parse(fmt,emit(fmt,EXAMPLE[::-1]))
            with self.assertRaises(Problem) as cm:
                bind(doc,dict(t=100),['v'])
            self.assertEqual(cm.exception.stage,'order')
            self.assertEqual(dict(bind(doc,dict(t=100),['v'],True)),dict(EXAMPLE))
        for bad in ['@missing','@rise','@v']:
            doc=deepcopy(EXAMPLE)
            doc[0][1][1]=bad
            with self.assertRaises(Problem):
                bind(doc,dict(t=100),['v'],True)

    def test_boundary_controls(self):
        for k,t in TASKS.items():
            states={None:t['inputs']}
            for step,parent,edit in sequence(k,t['inputs']):
                p=states[step]=dict(states[parent],**edit)
                self.assertTrue(allowed(k,p))
                self.assertTrue(all(i['ok'] for i in inspect_values(rows(k),p).values()))
            for _,parent,name,_,bad in boundaries(k):
                for v in bad:
                    p=dict(states[parent],**{name:v})
                    self.assertFalse(allowed(k,p))
                    self.assertFalse(all(i['ok'] for i in inspect_values(rows(k),p).values()))

    def test_read_scoring(self):
        for k,t in READ.items():
            self.assertTrue(all(score(k,json.dumps(t['answer'])).values()))
            bad=dict(t['answer'],value=0)
            self.assertEqual(score(k,json.dumps(bad)),dict(syntax=True,relation=True,numeric=False))
            self.assertFalse(score(k,'{"objects":["j"],"invariant":"A","value":true}')['syntax'])

    def test_exposure(self):
        plan=freeze.schedule()
        req={k:freeze.request(**info) for k,info in plan.items()}
        report=freeze.exposure(req,plan)
        self.assertEqual(len(report['requests']),180)
        key=next(iter(plan))
        req[key]['messages'][0]['content']+=' 8247'
        with self.assertRaises(ValueError):
            freeze.exposure(req,plan)


if __name__=='__main__':
    unittest.main()
