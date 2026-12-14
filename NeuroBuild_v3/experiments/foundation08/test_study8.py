"""Non-CAD checks. No answers from these tests enter requests."""
import unittest
import json
from base8 import *
import pairs8 as p
import oracle8 as o
import sampling as s
import evaluate8 as ev

class Study8(unittest.TestCase):
    def test_one_fresh_request_per_role(self):
        blocks=list(s.blocks(p))
        self.assertEqual(54,len({b['key'] for b in blocks}))
        for scope in '678':
            selected=[b for b in blocks if b['scope']==scope]
            self.assertEqual(18,len(selected))
            orders=Counter()
            for b in selected:
                self.assertEqual(set(b['order']),{'R0a','R0b','R1a','R1b','G0','G1','G2'})
                orders[tuple(m for m in b['order'] if m.startswith('G'))]+=1
                for name in b['order']:
                    body=s.payload(p,b,name)
                    self.assertEqual(body['options'],dict(temperature=.2,top_p=.9,num_ctx=16384,
                                     num_predict=2048,seed=b['seed']))
                    self.assertFalse(body['think'])
            self.assertEqual(sorted(orders.values()),[3]*6)
            for side in 'ab':
                self.assertEqual(9,sum(next(m for m in b['order'] if m.endswith(side))[:2]=='R0'
                                       for b in selected))

    def test_reference(self):
        o.check()
        for g,cs in p.PAIR.items():
            for c in cs:
                rhs=json.loads(o.ref_r(c))
                direct=ev.relation_states(c,p,o,g,'R0',ev.packet(o.ref_r(c)))
                equations=json.dumps([k+'='+str(v) for k,v in rhs.items()])
                solver=ev.relation_states(c,p,o,g,'R1',ev.packet(equations))
                self.assertTrue(solver['all'])
                self.assertEqual(direct['trees'],solver['trees'])
                for mode in ['G0','G1','G2']:
                    h=ev.shape_plan(p,g,mode,ev.packet(o.ref_g(g)))
                    doc,err,info=ev.combine(p.TASKS[c],solver,h)
                    self.assertTrue(doc and not err)
                    self.assertLessEqual(info['commands'],64)

    def test_numerical_edit_late_failure(self):
        rec=ev.packet('["(H-419)*d=730*(H-419)"]')
        r=ev.relation_states('fixedtop',p,o,'level','R1',rec)
        self.assertTrue(r['initial'])
        self.assertFalse(r['all'])
        self.assertIn('unique',r['states']['y']['error'])

    def test_combined_expansion(self):
        h=json.loads(o.ref_g('level'))
        while len(h)<64:
            h.append(dict(id='v'+str(len(h)),op='+',left=1,right=2))
        r=ev.relation_states('fixbase',p,o,'level','R0',ev.packet(o.ref_r('fixbase')))
        gg=ev.shape_plan(p,'level','G2',ev.packet(json.dumps(h)))
        self.assertEqual(gg['stage'],'ok')
        _,err,_=ev.combine(p.TASKS['fixbase'],r,gg)
        self.assertEqual(err['join'][0],'expansion')

    def test_no_substitution_for_cutoff(self):
        g='level'
        h=ev.shape_plan(p,g,'G1',dict(stage='truncated',text=o.ref_g(g)))
        r=ev.relation_states('fixbase',p,o,g,'R0',ev.packet(o.ref_r('fixbase')))
        doc,error,_=ev.combine(p.TASKS['fixbase'],r,h)
        self.assertIsNone(doc)
        self.assertEqual(error['G'][0],'truncated')
