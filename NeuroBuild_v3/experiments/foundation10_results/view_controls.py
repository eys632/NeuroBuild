"""Create the stopped-run calibration page from its exact, archived local HTML."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re

LAB = Path(__file__).resolve().parents[2] / "runtime/foundations/10"
ORIGINAL = "7308687f98b76a4f674dfab3aaf38a4c589b8d5da9ea19e04d30f25d6fc6b202"
TARGET = "calibration_only.html"
STYLE = """
#scope{display:flex;flex-wrap:wrap;gap:10px 20px;align-items:center;justify-content:space-between;
 border-left:5px solid #b54926;padding:13px 16px;background:#fff3e8;margin-bottom:14px;border-radius:4px}
#scope h2{color:#922f14;font-weight:750;margin-bottom:2px}
#scope p{font-size:13px}
#scope .counts{display:flex;flex-wrap:wrap;gap:6px}
#scope strong{background:white;padding:5px 10px;border:1px solid #e6c6b4;border-radius:6px}
#issueBox{max-width:100%}
#issue{color:#893a1c;border-color:#cfaf9c}
@media(max-width:790px){#scope{padding:11px}#scope h2{font-size:16px}#scope strong{font-size:12px}}
"""
NOTICE = """
<section id="scope" aria-labelledby="stop">
<div><h2 id="stop">예비 요청 후 감시 중단 · 본시험 미시작</h2>
<p>예비 응답을 받지 못해 모델 성능은 미측정입니다. 아래 비교는 연구자가 만든 교정 설계 33건만 보여 줍니다.</p>
<p>기준 설계 12건 · 동등 대안 12건 · 의도적 결함 9건</p></div>
<div class="counts" aria-label="본시험 요청 전송 건수">
<strong>자연어 전송 0 / 72건</strong><strong>계산 진단 전송 0 / 24건</strong></div>
</section>
"""
SHORTCUT = """
$('mode').add(new Option('기준과 선택 설계','baseline'))
input('issue',[['','결함 9건 중 선택'],...db.cases.filter(c=>c.first).map(
 c=>[c.key,names[c.family]+' '+c.intent+' · '+arms[c.arm]])])
$('issue').onchange=()=>{
 const c=db.cases.find(c=>c.key===value('issue'))
 if(c)locate(c,c.first)
 $('issue').value=''
}
"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify(payload):
    cases = payload["cases"]
    require(payload["controls"] is True and len(cases) == len({c["key"] for c in cases}) == 33
            and all(c["text"] is None and c["seed"] == 0 and len(c["states"]) == 15 for c in cases),
            "expected calibration only")
    require(Counter(c["arm"] for c in cases if not c["first"]) == {"reference": 12, "alternative": 12},
            "unexpected calibration mix")
    rows = [r for c in cases for r in c["states"].values()]
    require(sum(r["saved"] for r in rows) == 429 and
            Counter(r["status"] for r in rows if not r["saved"]) == {"guard": 64, "unreached": 2}
            and all(r["objects"] and all(o["sha256"] in payload["meshes"] for o in r["objects"].values())
                    for r in rows if r["saved"]), "missing calibration geometry")


def decorate(text):
    # Keep all measurements, requests, meshes and the camera untouched. At a
    # defect's first state, compare with the reference at that same edit.
    changes = [
        ("<title>NeuroBuild 10 · 편집 실측 비교</title>", "<title>연구 10 · 교정 설계 33건 · 본시험 미시작</title>"),
        ("</style>", STYLE + "</style>"),
        ("<main>", "<main>" + NOTICE),
        ('<button id="failure"', '<label id="issueBox">결함 바로가기<select id="issue"></select></label>\n'
                                '<button id="failure"'),
        ("...new Set(list.map(c=>c.arm))",
         "...new Set(list.map(c=>c.arm).filter(a=>value('mode')!=='baseline'||a!==firstArm))"),
        ("const primary=sel(i,a)", "const primary=sel(i,a)\n if(value('mode')==='baseline')return [sel(i,firstArm),primary]"),
        ("includes(c.arm)?'change':'arms'", "includes(c.arm)?'baseline':'arms'"),
        ("overview();route()", SHORTCUT + "overview();route()"),
        ('<footer id="notes">', '<footer id="notes">연산의 출력 연결은 명령의 참조 경로입니다. '
                               '형상에 미친 영향은 편집 전후 실측값과 함께 확인하세요. '),
    ]
    for token, replacement in changes:
        require(text.count(token) == 1, "unexpected viewer template")
        text = text.replace(token, replacement)
    return text


def render(raw):
    require(sha256(raw).hexdigest() == ORIGINAL, "unexpected input digest")
    text = raw.decode("utf-8")
    block = text.split('<script type="application/json" id="data">', 1)[1].split("</script>", 1)[0]
    verify(json.loads(block))
    result = decorate(text)
    require(result.count(block) == 1, "embedded evidence changed")
    return result.encode("utf-8")


def create(out):
    out = out.absolute()
    run = out.parent.parent
    require(run.parent == LAB and re.fullmatch(r"s10-[0-9]{8}-p[0-9]{2}", run.name)
            and re.fullmatch(r"analysis-[0-9]{8}-[0-9]{6}", out.parent.name)
            and out.name == "controls" and out.resolve() == out and out.parent.is_dir(),
            "private analysis directory required")
    original = run / "operations/visual/viewer10_controls.html"
    require(original.resolve(strict=True) == original and original.is_file()
            and original.stat().st_size <= 8 << 20, "unexpected calibration source")
    raw = render(original.read_bytes())
    out.mkdir(mode=0o700, exist_ok=True)
    require(out.stat().st_uid == os.getuid() and not out.stat().st_mode & 0o077, "private output required")
    with (out / TARGET).open("xb") as stream:
        stream.write(raw)
    return sha256(raw).hexdigest()


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    print(TARGET, create(parser.parse_args().out))
