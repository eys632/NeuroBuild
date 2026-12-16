import unittest

import relations


class PlacementEvidence(unittest.TestCase):
    def test_signed_offsets_and_nonzero_base(self):
        for align, start in (("min", -4), ("center", -9), ("max", -14)):
            record = dict(base=7, offset=-11, size=10, start=start)
            self.assertEqual(relations.inverse(record, align), 0)
            record["size"] += 4
            self.assertEqual(relations.inverse(record, align), {"min": 0, "center": 2, "max": 4}[align])

    def test_unobserved_is_never_success(self):
        states = {i: dict(interval_ok=None) for i in range(13)}
        self.assertEqual(relations.classify(states), "unknown")
        for i in range(12):
            states[i]["interval_ok"] = True
        self.assertEqual(relations.classify(states), "partial")
        states[12]["interval_ok"] = False
        self.assertEqual(relations.classify(states), "mismatch")
        states[12]["interval_ok"] = True
        self.assertEqual(relations.classify(states), "all_valid")

    def test_lexical_mention_is_not_an_executable_object(self):
        fields = relations.description('[{"op":"place"}]', "natural", "operator")
        self.assertEqual(fields["standalone"], 1)
        embedded = relations.description('[{"x":{"op":"place"}}]', "natural", "operator")
        self.assertEqual(embedded["standalone"], 0)
        broken = relations.description('[{"x":"place"', "natural", "operator")
        self.assertTrue(broken["literal_place"])
        self.assertFalse(broken["json_list"])

    def test_numeric_literal_and_bound_expression_are_distinct(self):
        for expr, is_literal in [('{"start":"(4 + 2) / 5"}', True), ('{"start":-4}', True),
                                 ('{"start":"m + 1"}', False)]:
            self.assertIs(relations.description(expr, "diagnostic", "direct")["literal_arithmetic"],
                          is_literal)
