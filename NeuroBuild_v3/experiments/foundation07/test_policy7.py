"""Offline fixed-policy checks. No model, browser or CAD is required."""
import unittest
from grade7 import assignments, initial, originals, ordering, plan
from common7 import *
from trials import feedback, body, packet, adopt, points
from pairs7 import *
from controls7 import fixtures, checks
from interface import calculate
import oracle7
from collections import Counter
from tables7 import cross

class TestPolicies(unittest.TestCase):
    def test_schedule(self):
        items=assignments()
        for scope in ['new','old']:
            v=[a for a in items if a['scope']==scope]
            self.assertEqual(len(v),18)
            self.assertEqual(Counter(a['order'] for a in v),{ordering(i):3 for i in range(6)})
            self.assertEqual(Counter(a['seed'] for a in v),dict.fromkeys(SEEDS,6))

    def test_role_split(self):
        for a in assignments():
            if a['first']:
                p=originals(a)
                x,y=PAIR[a['group']]
                self.assertNotEqual(p['1'],p['2'])
                for c in x,y:
                    self.assertNotIn(TASKS[c]['request'],p['G']['messages'][1]['content'])
                for q in p.values():
                    self.assertFalse(q['think'])
                    self.assertEqual(q['options']['num_ctx'],16384)
                    self.assertEqual(q['options']['num_predict'],2048)

    def test_no_data_shared(self):
        first=dict(text='[{',stage='truncated')
        public=packet(TASKS['lean'],DIMS['incline'],COMMON['incline'],first,[])
        r=feedback(public)
        self.assertEqual(body(r,'C',101),body(r,'D',101))
        self.assertNotIn('한도 종료',body(r,'B',101)['messages'][1]['content'])
        self.assertIn('한도 종료',body(r,'C',101)['messages'][1]['content'])

    def test_unknown_center(self):
        inputs=[dict(test=dict(d=308),read=dict(d=None),change=dict(d=None),cuts={'X':[[0,7]]})]
        v=packet(TASKS['quarter'],DIMS['perforation'],COMMON['perforation'],dict(text='[]',stage='ok'),inputs)
        r=feedback(v)
        self.assertIn('개구 검출 불가',r['feedback'])
        self.assertIn('null',r['feedback'])
        self.assertTrue(body(r,'D',303)['messages'][1]['content'].startswith(body(r,'C',303)['messages'][1]['content']))
        v['score']=True
        with self.assertRaises(subprocess.CalledProcessError):
            subprocess.run([sys.executable,'-I','-B',str(HOME/'review_prompt.py')],input=encode(v),
                           check=True,capture_output=True)

    def test_keep_rule(self):
        first=dict(text='a',stage='ok')
        for text,stage,action in [(' KEEP\n','ok','keep'),('keep','ok','replace'),('a','ok','identical'),
                     ('KEEP','truncated','truncated'),('','ok','replace'),(None,'transport','transport')]:
            rec=dict(text=text,stage=stage)
            a,b=adopt(first,rec)
            self.assertEqual(a,action)
            self.assertIs(b,first if action=='keep' else rec)

    def test_both_errors_retained(self):
        rr=dict(stage='ok',text='{"d":"L","e":"L*tan(a)"}')
        gg=dict(stage='ok',text='{')
        x,err=plan('plane','ray',rr,gg)
        self.assertIsNone(x)
        self.assertEqual(set(err),{'R','G'})
        self.assertEqual(err['R'][0],'types')

    def test_cutoff_does_not_pass(self):
        gg=dict(stage='truncated',text=oracle7.ref_g('rib'))
        rr=dict(stage='ok',text=oracle7.ref_r('overlap'))
        self.assertIsNone(plan('overlap','rib',rr,gg)[0])

    def test_reversals(self):
        for g,(u,v) in PAIR.items():
            saved=[]
            for c in [u,v]:
                t=TASKS[c]
                p=t['inputs']
                ps={}
                vals={}
                r=relation(oracle7.ref_r(c),t,DIMS[g])
                for s,parent,ed in oracle7.sequence(c,p):
                    self.assertEqual(len(ed),int(parent is not None))
                    ps[s]=dict(ps[parent] if parent else p,**ed)
                    self.assertTrue(oracle7.allowed(c,ps[s]))
                    vals[s]=calculate(r,ps[s])
                self.assertEqual(ps['xy'],ps['yx'])
                self.assertEqual(ps['xy_back'],p)
                self.assertEqual(ps['yx_back'],p)
                for near,parent,key,ok,bad in oracle7.boundaries(c):
                    self.assertEqual(ps[near][key],ok)
                    for x in bad:
                        self.assertFalse(oracle7.allowed(c,dict(ps[parent],**{key:x})))
                saved.append(vals)
                probes=points(DIMS[g],SENSORS[g])
                for dim in DIMS[g]:
                    self.assertEqual({v[dim]-probes[0][dim] for v in probes},{-31,0,46})
                    for trial in probes:
                        self.assertTrue(all(abs(trial[dim]-v[dim])>1e-5 for v in vals.values()))
            for key in DIMS[g]:
                self.assertAlmostEqual(saved[0]['start'][key],saved[1]['start'][key])
            self.assertTrue(any(abs(saved[0][s][k]-saved[1][s][k])>.1 for k in DIMS[g] for s in ('x','y','xy')))

    def test_negatives_and_alternatives(self):
        self.assertEqual(len(fixtures()),8)
        for g,rec in fixtures().values():
            geometry(rec['text'],TASKS[PAIR[g][0]],DIMS[g])
        for label,g,src in checks():
            if label!='strict':
                with self.assertRaises(Problem):
                    geometry(src,TASKS[PAIR[g][0]],DIMS[g])

    def test_balanced_switches(self):
        self.assertEqual(cross(dict(a=True,b=False,c=True,d=False),dict(a=False,b=False,c=True,d=True)),
                         dict(n=4,both=1,neither=1,gain=1,loss=1,net=0))

if __name__=='__main__':
    unittest.main()
