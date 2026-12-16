"""Private read-only viewer. Export once after both grades agree, without model or CAD."""
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths11 import RUN


def collect(read):
    primary = read("primary.json")
    if primary != read("replay.json"):
        raise ValueError("grade mismatch")
    doc = json.loads(primary)
    freeze = read("frozen/freeze.json")
    if sha256(freeze).hexdigest() != doc["seal"] or read("seal.sha256").decode().strip() != doc["seal"]:
        raise ValueError("seal mismatch")
    hashes = json.loads(freeze)["files"]

    def frozen(name):
        raw = read("frozen/" + name)
        if sha256(raw).hexdigest() != hashes[name]:
            raise ValueError("file mismatch")
        return json.loads(raw)

    slots = frozen("assignments.json")
    if len(slots) != 144:
        raise ValueError("missing slots")
    records = {}
    for i, (slot, row) in enumerate(zip(slots, doc["rows"], strict=True)):
        key = f'{row["family"]}{row["intent"]}-{row["seed"]}-{row["arm"]}'
        if (key in records or any(row[k] != v for k, v in slot.items())
                or hashes[f"{i+2:03d}.json"] != row["request_sha"]):
            raise ValueError("assignment mismatch")
        raw = read(f"live/journal/main/{i:03d}.response")
        if sha256(raw).hexdigest() != row["response_sha"]:
            raise ValueError("response mismatch")
        content = json.loads(raw).get("message", {}).get("content", "")
        if not isinstance(content, str):
            raise ValueError("invalid content")
        records[key] = dict(body=content, **{k: row[k] for k in (
            "states", "axis", "format_ok", "final", "first", "reason", "envelope")})
    return dict(records=records, summary=doc["summary"], truth=frozen("truth.json"),
                briefs=frozen("public.json"), digest=sha256(primary).hexdigest())


PAGE = """<!doctype html>
<html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-@HASH@'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>연구 11 · 편집 가능한 위치 관계</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f1f5f5;color:#172b38;font:15px/1.55 system-ui,sans-serif;
font-variant-numeric:tabular-nums;word-break:keep-all;overflow-wrap:anywhere}
main{max-width:1080px;margin:auto;padding:22px 18px}header,.bar{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
h1,h2,p{margin:0}h1{font-size:clamp(20px,3vw,28px)}h2{font-size:17px}
small,footer,label{color:#526674;font-size:13px}strong{color:#006b67;font-size:18px}
article,section,blockquote{background:white;border:1px solid #d8e2e6;border-radius:12px;margin:10px 0;overflow:auto}
table{border-collapse:collapse;width:100%;white-space:nowrap;font-size:14px}
td,th{text-align:right;padding:5px 13px;border-bottom:1px solid #ecf0f2}th{background:#1c3448;color:white;font-weight:500}
td:first-child,th:first-child{text-align:left}tr:last-child td{border-bottom:none}tr.selected{background:#e0f5f0}
select,button{border:1px solid #bfd1d8;background:white;border-radius:6px;font:inherit;color:#17405a;padding:5px 8px;cursor:pointer}
button:disabled{opacity:.58;cursor:default}button:enabled:hover,select:hover{border-color:#068176;background:#e0f5f0}
nav{display:flex;gap:8px;align-items:end;flex-wrap:wrap;margin-top:10px}select{display:block;font-size:14px}
blockquote{padding:9px 14px;border-left:4px solid #49768b;font-size:14px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}article{margin:0;min-width:0;padding:12px 14px}
pre{white-space:pre-wrap;word-break:break-word;overflow-wrap:anywhere;color:#213f56;background:#f2f6fa;
padding:10px;border-radius:6px;margin:5px 0 8px;font:14px/1.5 ui-monospace,monospace}
.ok,.no{font-weight:650}.ok{color:#006b67}.no{color:#aa3922}
article td,article th{padding:5px 7px;font-size:13px}article p{font-size:13px;margin-top:8px}
.axis{margin:12px 0;padding:12px 16px;overflow:hidden}
.track{display:grid;grid-template-columns:84px auto;align-items:center;gap:8px;font-size:13px;margin:5px 0}
.rail{height:11px;background:#edf1f3;position:relative;border-radius:2px}
.band{height:100%;position:absolute;min-width:1px;border-radius:2px}
.ruler{display:flex;justify-content:space-between;margin-left:92px;color:#536575;font-size:12px}
.mark{position:absolute;width:1px;top:-2px;height:15px;background:#314456}
@media(min-width:781px){article pre{max-height:165px;height:146px;overflow:auto}}
footer{margin-top:12px}summary{cursor:pointer;padding:7px 0}
@media(max-width:780px){.grid{grid-template-columns:1fr}main{padding:14px 10px}article{padding:10px}td,th{padding:6px 9px}}
</style>
<main>
<header><div><small>NEUROBUILD　/　기초 연구 11　·　저장 응답 재채점 일치</small>
<h1>편집해도 두 의도의 위치가 모두 맞았나?</h1></div><strong id="delta"></strong></header>
<section><table><thead><tr><th>군 · 출력</th><th>현재값</th><th>두 의도 /18</th><th>종류 /6</th>
<th>형식 /36</th><th>최초 /36</th><th>최종 /36</th><th>편집 탈락</th></tr></thead><tbody id="totals"></tbody></table></section>
<div class="bar"><small>같은 종류·시드에서 두 의도가 모두 13상태를 통과해야 한 쌍 성공</small>
<div><button id="gain"></button> <button id="loss"></button></div></div>
<nav id="controls"></nav>
<blockquote><b id="question"></b><p id="quote"></p></blockquote>
<div id="input" class="bar"></div>
<div class="grid" id="comparison"></div>
<section id="plot" class="axis"></section>
<details><summary>전체 13상태의 두 끝 비교</summary><section><table id="all"></table></section></details>
<footer>단위 mm · 각 끝의 절대차 10⁻⁹ 이내. 화면은 소수점 아래 최대 12자리까지 표시한다.
원문과 질문 대상은 네 군에 공통이며 C·D에는 현재 입력값을 주지 않았다. 처음과 같은 값으로 돌아오는 경로를 포함해 서로 다른 입력은 8개다.
한 축의 수치 진단이며 CAD 형상은 평가하지 않았다.<br>비공개 검토용 · 최초 채점과 재채점 파일 SHA-256　<span id="hash"></span></footer>
</main>
<script id="evidence" type="application/json">@DATA@</script>
<script>@CODE@</script></html>"""


SCRIPT = r"""
'use strict';
const by = id => document.getElementById(id);
const data = JSON.parse(by('evidence').textContent);
const s = data.summary;
const el = (parent,tag,value,cls) => {
  const out = document.createElement(tag);
  if(value != null) out.textContent = value;
  if(cls) out.className = cls;
  parent.appendChild(out);
  return out;
};
function line(parent,items,header=false,selected=false) {
  const row = el(parent,'tr',null,selected?'selected':'');
  for(const v of items) el(row,header?'th':'td',v);
}
const labels = {A:'A 직접식',B:'B 관계식',C:'C 직접식',D:'D 관계식'};
const names = ['차음판 · 짧은 판 j','통풍구 · 칸막이','차양 · 윗부재','배수로 · 빈 공간','T자 개구부 전체','선반 · 가운데 판 j'];
const aliases = ['최초','첫 변수','두 변수','둘째 복원','최초 복원','둘째 변수','두 변수 역순','첫 변수 복원','최초 복원','추가 1','추가 2','경계 준비','허용 경계'];
const edits = Object.keys(data.truth['1'].a);
const number = v => v == null ? '—' : String(+v.toFixed(12));
const span = r => r.lo == null ? '계산 불가' : '['+number(r.lo)+', '+number(r.hi)+']';
const inputs = r => Object.entries(r.inputs).map(([k,v])=>k+'='+v).join(' · ');
by('hash').textContent=data.digest;
const pp = s.pair.BA.pp;
by('delta').textContent = '주 비교　B − A　'+(pp>0?'+':'')+pp.toFixed(1)+'%p';
function select(label,values,titles) {
  const box = el(el(by('controls'),'label',label),'select');
  values.forEach((v,i)=>el(box,'option',titles?titles[i]:v).value=v);
  box.onchange = () => render(box!==edit);
  return box;
}
const family = select('대상',[1,2,3,4,5,6],names);
const intent = select('의도',['a','b']);
const seed = select('시드',[101,202,303]);
const mode = select('비교',['AB','CD','AC','BD'],['A · B 현재값 제공','C · D 현재값 숨김','A · C 직접식','B · D 관계식']);
const edit = select('편집',edits.slice(1),edits.slice(1).map((k,i)=>k+' · '+aliases[i+1]));
function render(reset) {
  const id = family.value + intent.value;
  const truth = data.truth[family.value][intent.value];
  const chosen = [...mode.value].map(a=>data.records[id+'-'+seed.value+'-'+a]);
  if(reset) edit.value=edits.slice(1).find(k=>chosen.some(r=>r.states[k].ok!==r.states.start.ok))||'x';
  const step = edit.value;
  by('totals').replaceChildren();
  for(const [a,r] of Object.entries(s.arms)) {
    line(by('totals'),[labels[a], 'AB'.includes(a)?'제공':'숨김',r.pairs+' ('+(r.pairs/18*100).toFixed(1)+'%)',
       r.any,r.format_ok,r.initial,r.final,r.lost],false,mode.value.includes(a));
  }
  by('question').textContent = '원문　/　'+names[family.value-1]+'의 '+chosen[0].axis+'축 구간';
  by('quote').textContent = data.briefs[id].quote;
  by('input').textContent = '평가 입력　'+inputs(truth.start)+'　→　'+step+'　'+inputs(truth[step]);
  by('comparison').replaceChildren();
  chosen.forEach((r,index)=>{
    const panel=el(by('comparison'),'article');
    const head=el(panel,'div',null,'bar');
    el(head,'h2',labels[mode.value[index]]);
    const n=edits.filter(k=>r.states[k].ok).length;
    el(head,'b',(r.final?'최종 성공':!r.format_ok?'형식 실패':'최종 실패')+' · '+n+'/13',r.final?'ok':'no');
    el(panel,'pre',r.body||'출력 없음');
    const table=el(panel,'table');
    line(table,['상태','기대 구간','제출 구간','판정'],true);
    for(const k of ['start',step]){
      const row=r.states[k];
      line(table,[k==='start'?'최초':k,span(truth[k]),span(row),row.ok?'통과':'실패']);
    }
    const v=r.states[step];
    if(v.lo!=null){
      const err=['lo','hi'].map(k=>(v[k]-truth[step][k]).toExponential(3));
      el(panel,'p','선택 편집의 양 끝 오차　'+err.join(' / ')+' mm');
    }
    const why={'lo+hi':'두 끝 모두 불일치','lo':'시작 불일치','hi':'끝 불일치',
               'range: nonpositive size':'크기가 양수가 아님','syntax: invalid JSON':'올바른 JSON이 아님'};
    if(!r.final) el(panel,'p',(r.envelope==='truncated'?'출력 한도 · ':'')+'첫 실패　'+(r.first==='start'?'최초':r.first)+' · '+(why[r.reason]||r.reason),'no');
  });
  const plot=by('plot');
  plot.replaceChildren();
  const samples=[['기대 구간',truth[step],'#08796d'], ...chosen.map((r,i)=>[labels[mode.value[i]],r.states[step],i?'#916031':'#3d6292'])];
  const values=samples.filter(([,v])=>v.lo!=null).flatMap(([,v])=>[v.lo,v.hi]);
  const left=Math.min(0,...values),right=Math.max(0,...values),unit=100/(right-left);
  el(plot,'h2',step+' 편집 후 · '+chosen[0].axis+'축 위치');
  for(const [label,v,colour] of samples){
    const row=el(plot,'div',null,'track');
    el(row,'b',label).style.color=colour;
    if(v.lo==null){el(row,'span','계산 불가');continue;}
    const rail=el(row,'div',null,'rail');
    const fill=el(rail,'div',null,'band');
    Object.assign(fill.style,{left:(v.lo-left)*unit+'%',width:(v.hi-v.lo)*unit+'%',background:colour});
    fill.title=span(v)+' mm';
    el(rail,'div',null,'mark').style.left=(-left)*unit+'%';
    rail.setAttribute('aria-label',label+' '+fill.title);
  }
  const ruler=el(plot,'div',null,'ruler');
  el(ruler,'span',number(left)+' mm');el(ruler,'span','세로선은 원점');el(ruler,'span',number(right)+' mm');
  by('all').replaceChildren();
  line(by('all'),['상태','입력','기대 구간',...[...mode.value].map(k=>labels[k])],true);
  for(const k of edits) line(by('all'),[k,inputs(truth[k]),span(truth[k]),
    ...chosen.map(r=>span(r.states[k])+(r.states[k].ok?' 통과':' 실패'))],false,k===step);
}
function jump(id,title,items) {
  const btn=by(id);
  btn.textContent=title+' '+items.length+'건';
  btn.disabled=!items.length;
  let pos=0;
  btn.onclick=()=>{
    if(!items.length) return;
    const [f,i,t]=items[pos];
    family.value=f; intent.value=i; seed.value=t; mode.value='AB';
    btn.textContent=title+' '+(pos+1)+'/'+items.length;
    pos=(pos+1)%items.length;
    render(true);
  };
}
jump('gain','B 개별 회복',s.individual.BA.recovered);
jump('loss','B 개별 손실',s.individual.BA.lost);
if(!by('gain').disabled) by('gain').click();
else if(!by('loss').disabled) by('loss').click();
else render(true);
"""


def render(data):
    # Escape all HTML opening delimiters, including possible </script> tags.
    payload = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    digest = b64encode(sha256(SCRIPT.encode()).digest()).decode()
    return PAGE.replace("@HASH@", digest).replace("@CODE@", SCRIPT).replace("@DATA@", payload)


def main():
    os.umask(0o077)
    if RUN.resolve() != RUN or RUN.stat().st_mode & 0o077:
        raise ValueError("unsafe run directory")

    def read(relative):
        path = RUN / relative
        if path.resolve() != path or not path.is_file():
            raise ValueError("unsafe evidence path")
        return path.read_bytes()

    raw = render(collect(read)).encode()
    with (RUN / "review.html").open("xb") as stream:
        stream.write(raw)
    print("review.html", len(raw), sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
