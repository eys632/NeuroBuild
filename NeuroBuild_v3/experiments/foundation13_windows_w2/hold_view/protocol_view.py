"""Offline protocol viewer for the W2 load-only hold. No service or scoring calls."""
import hashlib
import json
from pathlib import Path
import sys

W2 = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(W2), str(W2 / "viewer")]
from analysis_w2 import LAB, score
import build


def verify_load_hold():
    live = LAB / "live"
    stop = json.loads((live / "interrupted.json").read_bytes())
    release = json.loads((LAB / "service/release.json").read_bytes())
    events = sorted(p.name for p in (live / "events").iterdir())
    if not (stop["confirmed"] == 0 and stop["submitted_upper"] == 1
            and stop["state"] == "dispatch_unknown"
            and events == ["000.reserve", "000.sent"]
            and release["returned"] is True and release["monitor"] == "non-desktop engine"):
        raise ValueError("this review is specific to the unresolved load-only hold")


# Keep the same axes, protocol controls, state matrix and CSP as the frozen viewer.
# Do not render comparisons, raw response panes or diagnostics with no responses.
HEADLINE = """function headline(){
  put("source","실제 세션 중단　·　본시험 전송 0 / 288","warn");
  for(const a of arms){
    const b=$("arm"+a);
    b.querySelector("strong").textContent="미전송";
    b.querySelector("i").style.display="none";
    b.querySelector("small").textContent="계획 72건　·　전송 0건";
  }
  put("metricLabel","두 의도 동시 성공률 차이");
  put("delta","미확정");
  $("mode").parentElement.style.display="none";
  $("gain").parentElement.style.display="none";
  $("gain").disabled=$("loss").disabled=true;
  put("note","GPU 감시가 연산 주체를 확인하지 못해 모델 로드 중 중단했습니다. "+
    "로드 요청 1건의 응답은 미확정입니다. 예비 요청과 본시험은 전송하지 않았습니다. "+
    "아래는 사전 규약의 기준과 기대 구간을 그대로 표시합니다. 미전송 건은 오답으로 세지 않으며 보조 채점도 하지 않았습니다.","alert");
}
"""


def review():
    verify_load_hold()
    bundle = score.scene_data()
    if len(bundle["scenes"]) != 12 or len(build.STATES) != 17:
        raise ValueError("unexpected protocol")
    page = build.render(dict(bundle=bundle, rows=[], mock=False, complete=False))
    old = (build.HERE / "review.js").read_text(encoding="utf-8")
    js = old.replace("미확정", "미전송")
    js = js[:js.index("function headline(){")] + HEADLINE + js[js.index("function matches("):]

    js = js.replace("확정 응답이 없습니다.", "표시된 값은 사전 규약의 기대값입니다.")
    js = js.replace("확정 응답이 없어 계산 결과를 표시하지 않습니다.", "다른 의도를 선택해 편집 후의 기대 위치를 비교할 수 있습니다.")
    page = page.replace(old, js).replace(build.digest(old), build.digest(js))
    return (page.replace("내부 면을 선택하면 편집 의도가 유지될까?", "본시험 전 중단 · 설계별 기대 위치")
            .replace("측정 상태", "규약 상태")
            .replace("17개 상태의 양 끝 오차", "17개 상태의 기대 구간")
            .replace("제출 − 기대 (mm)　·　셀을 선택하면 해당 단면과 응답을 표시합니다.", "셀을 선택하면 해당 실험군과 편집 상태로 이동합니다.")
            .replace("요청에서 지정한 관계", "사전 규약에 지정한 관계")
            .replace('<span class="pin">선택한 점</span>', "")
            .replace("<h3>모델이 선택한 관계</h3>", "")
            .replace('id="relation"', 'id="relation" hidden')
            .replace('id="rawLabel"', 'id="rawLabel" hidden')
            .encode("utf-8"))


if __name__ == "__main__":
    raw = review()
    path = build.private(LAB / "review/index.html")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
    print("review SHA-256", hashlib.sha256(raw).hexdigest())
