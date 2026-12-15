"""Pure template checks with in-memory, synthetic counts. No study files required."""
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

if __package__:
    from . import view_controls as view
else:
    import view_controls as view


def fixture():
    rows = []
    for i in range(495):
        if i < 429:
            rows.append(dict(saved=True, objects={"o": {"sha256": "mock"}}))
        else:
            rows.append(dict(saved=False, status="guard" if i < 493 else "unreached"))
    cases = [dict(key=str(i), text=None, seed=0, first=None if i < 24 else "start",
                  arm=("reference", "alternative", "fault")[i // 12],
                  states=dict(enumerate(rows[i * 15:(i + 1) * 15]))) for i in range(33)]
    return dict(controls=True, cases=cases, meshes={"mock": {}})


class CalibrationPage(unittest.TestCase):
    def test_unexpected_source_or_template(self):
        with self.assertRaisesRegex(ValueError, "digest"):
            view.render(b"untrusted")
        with self.assertRaisesRegex(ValueError, "template"):
            view.decorate("<main>")
        with self.assertRaisesRegex(ValueError, "private analysis"):
            view.create(view.LAB / "phase2")

    def test_no_model_or_mixed_cases(self):
        for mutation in (dict(text="synthetic response"), dict(seed=1), dict(arm="direct"),
                         dict(states={}), dict(key="1")):
            payload = fixture()
            payload["cases"][0].update(mutation)
            with self.subTest(keys=list(mutation)), self.assertRaises(ValueError):
                view.verify(payload)
        with self.assertRaises(ValueError):
            view.verify(dict(fixture(), controls=False))

    def test_missing_saved_shape(self):
        with self.assertRaisesRegex(ValueError, "geometry"):
            view.verify(dict(fixture(), meshes={}))

    def test_evidence_intact_and_study_status_visible(self):
        data = json.dumps(fixture())
        source = """<title>NeuroBuild 10 · 편집 실측 비교</title><style></style>
<main><button id="failure"></button></main>
<script type="application/json" id="data">%s</script>
<script>
...new Set(list.map(c=>c.arm))
const primary=sel(i,a)
includes(c.arm)?'change':'arms'
overview();route()
</script>
<footer id="notes"></footer>""" % data
        raw = source.encode()
        with patch.object(view, "ORIGINAL", sha256(raw).hexdigest()):
            updated = view.render(raw).decode()
        self.assertEqual(updated.count(data), 1)
        for phrase in ("본시험 미시작", "0 / 72건", "0 / 24건", "교정 설계 33건",
                       "기준과 선택 설계", "결함 바로가기", "locate(c,c.first)"):
            self.assertIn(phrase, updated)
        self.assertNotIn("innerHTML", updated)
        self.assertNotIn("fetch(", updated)


if __name__ == "__main__":
    unittest.main()
