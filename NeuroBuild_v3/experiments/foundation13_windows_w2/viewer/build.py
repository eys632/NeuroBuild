"""Seal the local reviewer into one offline, CSP-restricted HTML document."""
import argparse
import base64
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2] / "runtime/foundations/13_windows_w2"
STATES = ("start S restore_S L restore_L U restore_U K restore_K V restore_V "
          "reverse_U reverse_V UV LK all home").split()


def private(path):
    path = Path(path).resolve()
    if not path.is_relative_to(LAB.resolve()):
        raise ValueError("keep viewer data in the private W2 directory")
    return path


def digest(script):
    return base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()


def render(data):
    rows, complete = data["rows"], data["complete"]
    if type(data["mock"]) is not bool or type(complete) is not bool:
        raise ValueError("expected explicit completeness and mock flags")
    if complete and len(rows) != 288:
        raise ValueError("incomplete source marked complete")
    keys = set()
    for r in rows:
        key = (r["family"], r["intent"], r["seed"], r["arm"])
        if (key in keys or key[0] not in range(1, 13) or key[1] not in ("a", "b")
                or key[2] not in (101, 202, 303) or key[3] not in tuple("ABCD")):
            raise ValueError("unexpected or repeated assignment")
        keys.add(key)
        if not isinstance(r["verbatim"], str):
            raise ValueError("missing original response")
        for mode in ("official", "expanded", "quoted"):
            if set(r[mode]["states"]) != set(STATES):
                raise ValueError("missing state measurements")
    bundle = data["bundle"]
    payload = dict(rows=rows, complete=complete, mock=data["mock"], order=STATES,
                   **{field: bundle[field] for field in ("scenes", "specs", "truth")})
    # Never interpolate a response into a script, style or element attribute.
    raw = json.dumps(payload, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    raw = raw.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    template = (HERE / "template.html").read_text(encoding="utf-8")
    js = (HERE / "review.js").read_text(encoding="utf-8")
    return (template.replace("@@HASH@@", digest(js)).replace("@@JS@@", js)
            .replace("@@DATA@@", raw))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source")
    cli.add_argument("output")
    args = cli.parse_args()
    result = render(json.loads(private(args.source).read_bytes()))
    output = private(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as f:
        f.write(result.encode())
    print("viewer SHA-256", hashlib.sha256(result.encode()).hexdigest())
