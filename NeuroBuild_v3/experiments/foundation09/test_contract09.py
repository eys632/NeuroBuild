"""No calls and no model submissions. Exercise data boundaries with protocol canaries."""
from collections import Counter
import copy
import json
import unittest
from unittest.mock import patch
import socket

from compat09 import interface, lang, Problem, encode
from contract09 import BUDGET, packet, parts, decode_b, assemble, uses
from plan09 import PAIR, TASKS, COMMON, DIMS, build, keys, static_manifest, plan, traverse, documents

DEFINITION = dict(d={'from':'월드 원점','to':'o 윗면','axis':'+Z','unit':'mm'})


def probe(expr='99991+1'):
    return encode(dict(definitions=DEFINITION,expressions=dict(d=expr))).decode()


class MemoryLedger:
    """Controlled transport failure except for a fixed definition-only canary."""
    def __init__(self, readable):
        self.requests = {}
        self.skipped = []
        self.readable = readable

    def skip(self,key,reason):
        self.skipped.append(key)
        return dict(stage='skipped',text=None)

    def call(self,key,body):
        assert key not in self.requests
        self.requests[key] = encode(body)
        if self.readable and '-BR' in key:
            return dict(stage='ok',text=probe())
        return dict(stage='transport',text=None)

    def request(self,key):
        return self.requests[key]


class Contract(unittest.TestCase):
    def setUp(self):
        block = patch.object(socket.socket,'connect',side_effect=AssertionError('network'))
        block.start()
        self.addCleanup(block.stop)

    def test_budget_and_missing(self):
        frozen = static_manifest()
        self.assertEqual(len(keys()),396)
        self.assertEqual(Counter(k.split('-')[-1][0] for k in keys()),BUDGET)
        for readable in (False,True):
            buf = MemoryLedger(readable)
            count = 0
            for b,records in traverse(buf,frozen):
                for doc in documents(b,records):
                    count += 1
                    self.assertIsNone(doc['submitted']['doc'])
            self.assertEqual(count,288)
            self.assertEqual(len(buf.skipped),0 if readable else 72)
            self.assertEqual(len(buf.requests),396 if readable else 324)
            self.assertTrue(all('-BG' in k for k in buf.skipped))

    def test_excluded_fields_and_independent_turns(self):
        for b in plan():
            g = b['group']
            for r in b['roles']:
                prev = {'BR'+r[-1]:dict(stage='ok',text=probe())}
                raw = encode(build(b,r,prev)).decode()
                self.assertNotIn('99991',raw)
                self.assertNotIn(b['key'],raw)
                body = json.loads(raw)
                self.assertEqual([m['role'] for m in body['messages']],['system','user'])
                task = TASKS[PAIR[g][int(r.endswith('b'))]]
                other = TASKS[PAIR[g][int(not r.endswith('b'))]]
                with patch.dict(task,dict(title='CANARY',case='CANARY',edit=[99991],answer='CANARY',
                                          score='CANARY',filename='CANARY',id='CANARY')), \
                     patch.dict(other,dict(request='CANARY')):
                    self.assertEqual(encode(build(b,r,prev)).decode(),raw)
                user = body['messages'][1]['content']
                if r=='D':
                    self.assertTrue(user.startswith(COMMON[g]))
                    self.assertNotIn(task['request'],user)
                else:
                    self.assertTrue(user.startswith(task['request']))
                    self.assertNotIn(COMMON[g],user)
                    self.assertNotIn(other['request'],user)
                if r[0] in 'AB':
                    with patch.dict(DIMS,{g:{'d':'CANARY'}}),patch.dict(COMMON,{g:'CANARY'}):
                        self.assertEqual(encode(build(b,r,prev)).decode(),raw)
                if r[0]=='A':
                    self.assertNotIn('추가 입력',raw)
                    self.assertNotIn(interface.G_NOTE,raw)
                    self.assertEqual(user,interface.spec.prompt('F2',task)[1]['content'])
                if r[0]=='C':
                    with patch.dict(COMMON,{g:'CANARY'}):
                        self.assertEqual(encode(build(b,r,prev)).decode(),raw)

    def test_definition_gate(self):
        t = TASKS['slotmid']
        good = packet('BG',t,101,b_text=probe())
        self.assertEqual(good,packet('BG',t,101,b_text=probe('invalid*')))
        self.assertIsNone(decode_b(probe('invalid*'),t)[1])
        self.assertNotIn('99991',str(good))
        self.assertNotIn('99992',str(good))
        for text in ('W/2','W − w','절반을 계산','cut','extrude','o 윗면\n명령','o 세 배',
                     '중심 + X','100','o=H','@d','o\u200b','선택해','o '*50,'중심²','sin',''):
            fields = copy.deepcopy(DEFINITION)
            fields['d']['to'] = text
            obj = dict(definitions=fields,expressions={'d':1})
            with self.assertRaises(Problem):
                packet('BG',t,101,b_text=encode(obj).decode())
        for bad in ('{}','{"definitions":{},"definitions":{}}',
                    probe()[:-1]+',"command":"union"}',probe().replace('"mm"','"mm W/2"'),
                    probe().replace('"+Z"','"+Z H"'),probe().replace('"from"','"code"')):
            with self.assertRaises(Problem):
                packet('BG',t,101,b_text=bad)
        with self.assertRaises(ValueError):
            packet('A',t,101,dims={'d':'leak'})

    def test_shared_response_identity(self):
        for b in plan():
            records = {r:object() for r in b['roles']}
            for side in 'ab':
                self.assertIs(parts(records,'C',side)[0],parts(records,'D',side)[0])
                self.assertIs(parts(records,'D',side)[1],records['D'])
                self.assertIsNot(parts(records,'B',side)[0],parts(records,'C',side)[0])

    def test_reference_paths(self):
        rows = [['x',['*','@d',3]],['flag',['>','@e',10]],['a',['circle',[0,0,0],[0,0,1],10]],
                ['o',['extrude','@a',[0,0,'@x']]]]
        self.assertEqual(uses(rows,['o'],['d','e','q']),dict(d='solid',e='comparison',q='unused'))
        t = dict(inputs=dict(t=7),outputs=['o'])
        info = assemble('B',t,dict(stage='ok',text=probe('t*3')),
                        dict(stage='ok',text=lang.emit('F2',rows[2:]).replace('@x','@d')))
        self.assertEqual(info['use'],{'d':'solid'})
        self.assertIn('@t',info['doc'])
        self.assertNotIn('@d',info['doc'])
        self.assertIsNone(assemble('B',t,dict(stage='ok',text=probe('bad')),
                                   dict(stage='ok',text=lang.emit('F2',rows[2:]).replace('@x','@d')))['doc'])

    def test_frozen_references(self):
        from oracle09 import check
        self.assertEqual(set(check()),set(PAIR))


if __name__=='__main__':
    unittest.main()
