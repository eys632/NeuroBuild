"""Small design contract tests. No installation or CAD startup needed."""
import json
from pathlib import Path
import unittest
from author import build, equivalent, CASES, splice
from run import initial, sequence
from controls import mutate


class Contract(unittest.TestCase):
    def test_pair_semantics(self):
        for name in CASES:
            plans=build(name)
            self.assertTrue(equivalent(plans['C'],plans['D']))
            self.assertEqual(list(dict(plans['C']['commands'])),list(reversed(plans['D']['graph'])))
            self.assertTrue(all(d['inputs']==initial(name) for d in plans.values()))

    def test_lost_intent(self):
        for arm in 'ABCD':
            self.assertEqual(build('mid')[arm]==build('edge')[arm],arm in 'AB')

    def test_numeric_slots(self):
        for name in CASES:
            b=build(name)['B']
            nodes=dict(b['commands'])
            self.assertEqual(b['slots'].keys(),b['inputs'].keys())
            for k,(node,*path) in b['slots'].items():
                value=nodes[node]
                for index in path:
                    value=value[index]
                self.assertEqual(value,b['inputs'][k])
            self.assertFalse({v[0] for v in nodes.values()} & {'+','-','*','/','sin','cos'})

    def test_roundtrip(self):
        for name in CASES:
            states={}
            for key,parent,edit in sequence(name):
                if not parent:
                    states[key]=initial(name)
                    continue
                self.assertEqual(len(edit),1)
                states[key]={**states[parent],**edit}
            self.assertEqual(states['xy'],states['yx'])
            self.assertEqual(states['xy_back'],states['start'])
            self.assertEqual(states['yx_back'],states['start'])
            self.assertEqual(states['x'],states['xy_y0'])
            self.assertEqual(states['y'],states['yx_x0'])

    def test_insert_remove(self):
        for a in 'BCD':
            before=build('plain')[a]
            after=splice(before,True)
            self.assertEqual(after,build('notch')[a])
            self.assertEqual(splice(after,False),before)

    def test_operands(self):
        c=build('kit')['C']
        bad=mutate(build('kit')['C'],'binding')
        self.assertFalse(equivalent(bad,build('kit')['D']))
        self.assertEqual(dict(c['commands'])['last'][1],'@result')
        self.assertEqual(dict(bad['commands'])['last'][1],'@fixed')

    def test_no_driver_knowledge(self):
        text=(Path(__file__).parent/'engine.py').read_text('utf8')
        for forbidden in ('author','expected.json','observe.py','CASES','eval(','exec('):
            self.assertNotIn(forbidden,text)
        for name in CASES:
            for d in build(name).values():
                self.assertTrue(set(d) <= {'commands','units','slots','graph','limits','outputs','kind','inputs'})
                self.assertNotIn('.py',json.dumps(d))


if __name__=='__main__':
    unittest.main()
