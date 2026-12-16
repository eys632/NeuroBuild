import ast
import json
import unittest
from unittest.mock import patch

import paths11
import briefs10
import input11
import plan11
import schedule11
import guard10


class Inputs(unittest.TestCase):
    def test_no_solver_or_hidden_access(self):
        tree = ast.parse((paths11.HERE/'input11.py').read_text())
        for node in ast.walk(tree):
            self.assertNotIsInstance(node, (ast.Import, ast.ImportFrom, ast.Subscript))
            if isinstance(node, ast.Call):
                self.assertIn(ast.unparse(node.func), ('dict', 'enumerate', 'str', 'zip', "', '.join"))
        with patch.object(briefs10, 'states', side_effect=AssertionError('hidden path')):
            public = plan11.originals()
            plan, audit = plan11.make_plan(public)
        self.assertEqual(12, len(public))
        self.assertEqual(146, len(plan))
        self.assertFalse(any(audit['coincident_literals'].values()))
        for slot in schedule11.schedule():
            raw = plan[slot['key']]
            msg = json.loads(raw)['messages']
            self.assertEqual(raw, guard10.packet(msg, slot['seed']))
            self.assertNotIn(slot['key'], str(msg))
            self.assertEqual(len(msg), 2)
            self.assertLess(len(raw) + 2048 + 256, 16384)
            self.assertEqual('현재 입력값' in msg[1]['content'], slot['arm'] in 'AB')

    def test_mask_removes_only_current_values(self):
        original = plan11.originals()
        first, _ = plan11.make_plan(original)
        for item in original.values():
            item['inputs'] = dict.fromkeys(item['inputs'], 999999)
        second, _ = plan11.make_plan(original)
        for s in schedule11.schedule():
            self.assertEqual(first[s['key']] == second[s['key']], s['arm'] in 'CD')

    def test_all_pairs(self):
        slots = schedule11.schedule()
        schedule11.balance(slots)
        with self.assertRaises(ValueError):
            schedule11.balance(slots[::-1])
        for a in 'ABCD':
            self.assertEqual(36, len({(s['family'], s['seed'], s['intent'])
                                      for s in slots if s['arm'] == a}))
