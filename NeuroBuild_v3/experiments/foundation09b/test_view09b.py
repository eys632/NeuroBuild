"""In-memory tests. No study data, CAD, GPU, services or browser required."""
import json
import re
from types import SimpleNamespace
import unittest

import view09b as view


class Rendering(unittest.TestCase):
    def test_closed_document(self):
        sample = {"request": "</script><script>unsafe()</script>&가나다\u2028\u2029"}
        raw = view.document(sample)
        self.assertEqual(raw, view.document(sample))
        html = raw.decode()
        self.assertEqual(html.count("</script>"), 2)
        text = html.split('id="review-data">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(text), sample)
        self.assertNotIn("<", text)
        self.assertIn("default-src 'none'", html)
        script = html.split("<script>", 1)[1].split("</script>", 1)[0]
        for unsafe in ("require(", "import ", "fetch(", "XMLHttpRequest", "WebSocket", "eval(", ".innerHTML"):
            self.assertNotIn(unsafe, script)
        ids = re.findall(r'\bid="([^"]+)"', html)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(re.findall(r"\$\('([^']+)'\)", script)) - set(ids))
        for method in ("basis", "frame", "raster", "compare", "review"):
            self.assertEqual(script.count("function " + method + "("), 1)

    def test_terms_traceability(self):
        spec = {"from": "원점", "to": "보조기둥 중심", "axis": "+X", "unit": "mm"}
        text = json.dumps({"definitions": {"d": spec}}, ensure_ascii=False)
        req = "보조기둥의 중심"
        dims = {"d": "원점 기준 보조기둥 중심, +X, mm"}
        hit = dict(start=0, stop=4, word_stop=5, word="보조기둥의", suffix="의", evidence=["compound"])
        item = dict(key="d", field="to", index=0, token="보조기둥", status="admit", witnesses=[hit])
        row = dict(decision="new", first_sha=view.sha(text.encode()), public_sha=view.sha(req.encode()),
                   extras=[item])
        task = dict(request=req, outputs=["o"])
        answer = dict(first=text, dims=dims, geometry="untrusted")
        info = dict(dims=dims)
        data = view._terms(row, task, answer, info)
        self.assertEqual(data[0]["term"], "보조기둥")
        self.assertNotIn("untrusted", str(data))
        for replacement in (dict(answer, first=text+" "), dict(answer, dims={}), dict(answer, first="")):
            with self.assertRaises(ValueError):
                view._terms(row, task, replacement, info)
        hit["word_stop"] -= 1
        with self.assertRaises(ValueError):
            view._terms(row, task, answer, info)

    def test_unreached_never_substitutes_reference(self):
        row = dict(case="test", success=False, stage="syntax", errors={"G": "syntax"}, use={})
        info = dict(doc=None, dims={"d": "치수"}, errors=row["errors"])
        def steps(case, design, result, trees, registry, ref):
            self.assertIsNone(design)
            self.assertIsNone(result)
            return [dict(id="start", dimensions={}, reached=False, meshes={}, metrics=[])]
        reader = SimpleNamespace(_read_json=lambda _: row, _steps=steps, STAGES={"syntax":"구문 오류"},
                                 _diagnostics=lambda *_: {})
        ref = dict(steps=[dict(id="start", meshes={"o": "example"})])
        model = view._model(reader, view.HERE, row, info, {}, ref)
        self.assertFalse(model["reached"])
        self.assertFalse(model["steps"][0]["meshes"])
        self.assertIn("형상 명령", model["reason"])

    def test_outside_phase_denied(self):
        with self.assertRaises(ValueError):
            view.run(view.HERE)


if __name__ == "__main__":
    unittest.main()
