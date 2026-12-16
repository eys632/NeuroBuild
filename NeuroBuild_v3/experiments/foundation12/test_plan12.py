import ast
import json
import unittest
from unittest.mock import patch

import paths12
import briefs10
import input12
import plan12
import schedule12
from live12 import validate


class PublicInputs(unittest.TestCase):
    def test_no_private_interface(self):
        tree = ast.parse((paths12.HERE/'input12.py').read_text())
        for node in ast.walk(tree):
            self.assertNotIsInstance(node, (ast.Import, ast.ImportFrom, ast.Subscript))
            if isinstance(node, ast.Call):
                self.assertIn(ast.unparse(node.func), ('dict', 'enumerate', 'str', 'inputs.items', "', '.join"))
        with patch.object(briefs10, 'states', side_effect=AssertionError('private access')):
            public = plan12.public_fixtures()
            plan, audit = plan12.make_plan(public)
        validate(plan)
        self.assertEqual(len(set(audit['common'])), 36)
        self.assertEqual(set(audit['order'].values()), {6})
        for slot in schedule12.schedule():
            body = json.loads(plan[slot['key']])
            system, user = [m['content'] for m in body['messages']]
            self.assertEqual(system, input12.RULE+input12.BASE[slot['arm']])
            self.assertEqual(body['options']['seed'], slot['seed'])
            for marker in (slot['key'], '연구 12', '정답', '다른 의도', '시드', 'm17', 'p29', '−17 mm', '+29 mm'):
                self.assertNotIn(marker, system+user)
            self.assertIn('S='+str(input12.origins[slot['family']]), user)

    def test_non_base_change_rejected(self):
        true = input12.messages

        def drift(*args):
            msg = true(*args)
            if args[-1] == input12.BASE['C']:
                msg[1]['content'] += ' '
            return msg
        with patch.object(input12, 'messages', drift), self.assertRaisesRegex(ValueError, 'non-base'):
            plan12.make_plan(plan12.public_fixtures())
        with self.assertRaises(ValueError):
            schedule12.balance(schedule12.schedule()[::-1])
