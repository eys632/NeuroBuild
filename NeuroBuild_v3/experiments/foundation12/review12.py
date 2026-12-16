"""Private standalone paired view. Only the operator's export includes real text."""
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths12 import RUN
from grade12 import PRIMARY, MOVED, ORDER
from schedule12 import schedule


def collect(read):
    raw = read('primary.json')
    if raw != read('replay.json'):
        raise ValueError('different grades')
    doc = json.loads(raw)
    freeze = read('frozen/freeze.json')
    if sha256(freeze).hexdigest() != doc['seal'] or read('seal.sha256').decode().strip() != doc['seal']:
        raise ValueError('seal mismatch')
    pins = json.loads(freeze)['files']

    def frozen(name):
        body = read('frozen/' + name)
        if sha256(body).hexdigest() != pins[name]:
            raise ValueError('changed frozen file')
        return json.loads(body)

    slots = frozen('assignments.json')
    if len(slots) != 108 or slots != schedule():
        raise ValueError('assignment mismatch')
    public, truth = frozen('public.json'), frozen('truth.json')
    records = {}
    for i, (slot, row) in enumerate(zip(slots, doc['rows'], strict=True)):
        key = slot['key']
        packet = f'{i+2:03d}.json'
        if (key in records or any(row[k] != v for k, v in slot.items())
                or pins[packet] != row['request_sha']):
            raise ValueError('receipt mismatch')
        request = frozen(packet)['messages'][1]['content']
        if public[str(row['family'])+row['intent']]['quote'] not in request:
            raise ValueError('different quote')
        response = read(f'live/journal/main/{i:03d}.response')
        if sha256(response).hexdigest() != row['response_sha']:
            raise ValueError('different response')
        text = json.loads(response).get('message', {}).get('content', '')
        if not isinstance(text, str):
            raise ValueError('invalid text')
        pair = truth[str(slot['family'])][slot['intent']]
        if set(row['states']) != set(ORDER) or set(pair) != set(ORDER):
            raise ValueError('incomplete state table')
        for field, names in [('initial', ('start',)), ('final', PRIMARY), ('moved', MOVED), ('all17', ORDER)]:
            if row[field] != all(row['states'][s]['ok'] for s in names):
                raise ValueError('state verdict mismatch')
        records[key] = dict(body=text, request=request, **{k: row[k] for k in (
            'arm', 'family', 'intent', 'seed', 'axis', 'states', 'format_ok', 'initial', 'final',
            'moved', 'all17', 'first', 'reason', 'envelope')})
    arms = doc['summary']['arms']
    for arm in 'ABC':
        group = [r for r in records.values() if r['arm'] == arm]
        for field in ('format_ok', 'initial', 'final', 'moved', 'all17'):
            if sum(r[field] for r in group) != arms[arm][field]:
                raise ValueError('count mismatch')
        for field, verdict in [('pairs', 'final'), ('pairs17', 'all17')]:
            count = sum(all(records[f'f{f}-{i}-{s}-{arm}'][verdict] for i in 'ab')
                        for f in range(1, 7) for s in (101, 202, 303))
            if count != arms[arm][field]:
                raise ValueError('pair mismatch')
    return dict(records=records, arms=arms, truth=truth, briefs=public,
                order=ORDER, digest=sha256(raw).hexdigest())


PAGE = """<!doctype html>
<html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-@HASH@'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>연구 12 · 두 의도와 기준 위치</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#192f40;background:#f1f4f6;word-break:keep-all;overflow-wrap:anywhere;
font:14px/1.48 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1240px;margin:auto;padding:18px}h1,h2,h3,p{margin:0}h1{font-size:clamp(20px,3vw,27px)}h2{font-size:16px}h3{font-size:14px}
.bar,nav,.toggles,.controls{display:flex;align-items:center;gap:7px;flex-wrap:wrap}.bar{justify-content:space-between}
small,footer,label,.sub{font-size:13px;color:#516476}#delta{color:#095f60;font-size:19px}
.sheet,article,details{background:white;border:1px solid #d5dfe6;border-radius:11px;min-width:0}
.sheet,details{margin-top:10px}#metrics,.scroll{overflow:auto}
table{border-collapse:collapse;text-align:right;white-space:nowrap;width:100%;font-size:13px}
td,th{padding:4px 10px;border-bottom:1px solid #e9edf1}th{font-weight:600;background:#203b50;color:white}
td:first-child,th:first-child{text-align:left}tr:last-child td{border-bottom:0}tr.selected{background:#def2eb}
nav{justify-content:space-between;margin:14px 0 8px}.controls{margin-bottom:9px}
select,button{padding:5px 10px;color:#23425c;background:white;border:1px solid #beced9;border-radius:7px;
font:inherit;font-weight:530;cursor:pointer}button[aria-pressed=true]{color:white;background:#184972;border-color:#184972}
button:disabled{opacity:.6;cursor:default}button:enabled:hover,select:hover{border-color:#00736d}
button:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #3585ca;outline-offset:2px}
#input{padding:9px 13px;border-left:4px solid #227c77;border-radius:4px;background:#e2eeef;font-size:13px}
#comparison{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:11px;margin-top:10px}
article{padding:10px 13px;border-top:3px solid #146e69}
article:nth-child(2){border-top-color:#6b619a}article.focus{box-shadow:0 0 0 2px #2675bc}
article .bar{min-height:27px}article p{font-size:13px;margin-top:6px}
.quote{font-size:13px;white-space:pre-line;margin:5px 0 8px}
mark{color:#1a3445;background:#ffe8a5;border-radius:3px;font-weight:600}
pre{white-space:pre-wrap;overflow:auto;word-break:break-word;color:#163853;font:13px/1.35 ui-monospace,monospace;
background:#f1f5f9;margin:4px 0 8px;border-radius:6px;padding:7px 10px}
article td,article th{font-size:12px;padding:5px 6px}
.ok,.bad{font-weight:650}.ok{color:#00675f}.bad{color:#a13720}
#plot{padding:12px 16px}.track{display:grid;grid-template-columns:74px minmax(0,1fr) 175px;align-items:center;gap:9px;font-size:13px;margin:5px 0}
.rail{position:relative;height:10px;background:#edf1f5;border-radius:4px}.band,.origin{position:absolute}
.band{border-radius:4px;height:100%;min-width:1px}.origin{width:1px;top:-2px;height:14px;background:#1e3445}
details{overflow:hidden}summary{cursor:pointer;padding:10px 14px;font-weight:600}
#messages{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;padding:0 12px}
footer{padding:12px 0}
@media(min-width:901px){article{display:grid;grid-template-rows:subgrid;grid-row:span 6;row-gap:1px}
article pre{height:122px}article .scroll{align-self:start}}
@media(max-width:900px){#comparison,#messages{grid-template-columns:1fr}main{padding:12px 9px}article{padding:9px}
.toggles{gap:5px}.controls,nav{align-items:start}button,select{padding:6px 8px}
.track{grid-template-columns:65px 1fr}.track span{grid-column:2}td,th{padding:5px 8px}}
</style>
<main>
<header class="bar"><div><small>NEUROBUILD　/　기초 연구 12　·　비공개 검토　·　저장 응답 재채점 일치</small>
<h1>같은 최초 위치에서 두 의도가 어떻게 갈라졌나?</h1></div><strong id="delta"></strong></header>
<section class="sheet" id="metrics"><table><thead><tr><th>기준 위치 표현</th><th>형식 /36</th><th>최초 /36</th>
<th>주 13상태 /36</th><th>이동 4상태 /36</th><th>전체 17상태 /36</th><th>주 쌍 /18</th><th>전체 쌍 /18</th>
</tr></thead><tbody id="totals"></tbody></table></section>
<nav><div class="toggles" id="family" aria-label="종류"></div><div class="toggles" id="arm" aria-label="실험군"></div></nav>
<div class="bar">
<div class="controls"><label>시드 <select id="seed"></select></label><label>상태 <select id="edit"></select></label></div>
<div class="controls"><span class="sub">선택 군의 주 평가</span><button id="success"></button><button id="failure"></button></div>
</div>
<div id="input"></div>
<div id="comparison"></div>
<section class="sheet" id="plot"></section>
<details><summary>17상태 전체의 기준 위치와 양 끝</summary><div class="scroll"><table id="all"></table></div></details>
<details><summary>전송한 사용자 메시지 전문</summary><div id="messages"></div></details>
<footer>단위 mm · 오차는 제출값에서 기대값을 뺀 값이다. 전역 기준은 프로그램이 산출한 base다. 각 끝의 절대차가 10⁻⁹ 이하일 때 통과한다.
화면은 소수점 아래 최대 12자리까지 표시한다. 주 평가 13상태의 고유 입력은 8개다. 이동 4상태는 같은 응답에 S만 바꿔 적용했다.
한 쌍은 같은 종류와 시드의 두 의도가 모두 통과해야 성공이다. 실제 형상 조립은 평가하지 않았다.
<br>최초 판정과 재채점 SHA-256　<span id="hash"></span></footer>
</main>
<script id="evidence" type="application/json">@DATA@</script>
<script>@CODE@</script></html>"""


SCRIPT = r"""
'use strict';
const by=id=>document.getElementById(id);
const data=JSON.parse(by('evidence').textContent);
const el=(parent,tag,text,cls)=>{
  const node=document.createElement(tag);
  if(text!=null) node.textContent=text;
  if(cls) node.className=cls;
  parent.appendChild(node);
  return node;
};
const number=v=>v==null?'—':String(+v.toFixed(12));
const signed=v=>(v>0?'+':'')+number(v);
const span=r=>r.lo==null?'계산 불가':'['+number(r.lo)+', '+number(r.hi)+']';
const delta=(v,w)=>v.lo==null||w.lo==null?'계산 불가':['lo','hi'].map(k=>signed(v[k]-w[k])).join(' / ');
const inputs=r=>Object.entries(r.inputs).map(([k,v])=>k+'='+v).join(' · ');
const rate=n=>n+' ('+(n/18*100).toFixed(1)+'%)';
const labels={A:'A 전역식',B:'B 상대식',C:'C 기준점 이름'};
const names=['차음판','통풍구','차양','배수로','T자 개구부','선반'];
const targets=['짧은 판 j','두 구멍 사이 칸막이','윗부재인 차양','배수로 공간','개구부 전체','가운데 판 j'];
const reasons=[
  '긴 판이 늘면 중점은 증가량의 절반만큼, 오른쪽 끝은 증가량 전부만큼 움직인다.',
  '판이 길어지면 오른쪽 끝을 따르는 칸막이 a만 움직인다. b는 왼쪽 기준을 유지하고 S를 바꿀 때 움직인다.',
  '받침이 깊어지면 a는 접촉 길이 90을 유지한다. b는 뒤쪽 4분의 1 구간의 앞 경계를 따른다.',
  '판이 길어지면 a의 중심은 증가량의 3분의 1만큼 움직인다. b의 중심은 작은 끝에서 150을 유지한다.',
  'a는 벽 꼭대기를 따른다. b는 바닥 Z=0을 따르므로 벽의 높이나 S가 바뀌어도 개구부가 따라가지 않는다.',
  '전체 높이를 늘리면 a의 빈 높이가 비율에 맞춰 커진다. b의 아래 공백은 판 두께로 정해진다.'
];
const titles=['최초','첫 편집','두 변수','둘째 복원','최초 복원 1','둘째 변수','두 변수 역순','첫째 복원','최초 복원 2',
  '추가 1','추가 2','경계 준비','허용 경계','최초 S−17','최초 S+29','첫 편집 S−17','첫 편집 S+29'];
const title=k=>titles[data.order.indexOf(k)];
const why={'lo+hi':'양 끝 불일치','lo':'작은 끝 불일치','hi':'큰 끝 불일치','syntax: invalid JSON':'잘못된 JSON',
           'range: nonpositive size':'크기가 양수가 아님','syntax: unknown anchor':'허용되지 않은 기준점'};
const diff=data.arms.C.pairs-data.arms.A.pairs;
by('delta').textContent='두 의도 동시 성공　C − A　'+(diff>0?'+':'')+(diff/18*100).toFixed(1)+'%p';
by('hash').textContent=data.digest;
const chosen={family:'1',arm:'C'};
let focus=null;
function buttons(group,entries){
  for(const [value,label] of entries){
    const b=el(by(group),'button',label);
    b.dataset.value=value;
    b.onclick=()=>{chosen[group]=value;focus=null;render();};
  }
}
buttons('family',names.map((s,i)=>[String(i+1),s]));
buttons('arm',Object.entries(labels));
for(const s of [101,202,303]) el(by('seed'),'option',s).value=s;
data.order.forEach((k,i)=>el(by('edit'),'option',(i<13?'주 평가 · ':'이동 · ')+title(k)).value=k);
by('edit').value='x_p29';
by('seed').onchange=()=>{focus=null;render();};
by('edit').onchange=render;

function line(table,values,cls='',header=false){
  const row=el(table,'tr',null,cls);
  values.forEach(v=>el(row,header?'th':'td',v));
  return row;
}
function heading(table,values){line(table,values,'',true);}
function jump(id,label,pass){
  const b=by(id);
  const items=Object.values(data.records).filter(r=>r.arm===chosen.arm&&r.final===pass);
  const current=items.indexOf(focus);
  b.disabled=!items.length;
  b.textContent=label+' '+(!items.length?'없음':current<0?items.length+'건':(current+1)+'/'+items.length);
  b.onclick=()=>{
    if(!items.length) return;
    focus=items[(current+1)%items.length];
    chosen.family=String(focus.family);
    by('seed').value=focus.seed;
    by('edit').value=focus.first||'x_p29';
    render();
  };
}
function panel(row,truth,step,otherQuote){
  const card=el(by('comparison'),'article',null,focus===row?'focus':'');
  const h=el(card,'div',null,'bar');
  el(h,'h2','의도 '+row.intent+'　'+targets[row.family-1]+' · '+row.axis+'축');
  const badges=el(h,'div',null,'toggles');
  for(const [label,states] of [['주',data.order.slice(0,13)],['이동',data.order.slice(13)]]){
    const n=states.filter(k=>row.states[k].ok).length;
    el(badges,'b',label+' '+n+'/'+states.length,n===states.length?'ok':'bad');
  }
  const text=el(card,'div',null,'quote');
  const quote=data.briefs[row.family+row.intent].quote;
  for(const part of quote.match(/[^.]*\.|[^.]+$/g)) el(text,otherQuote.includes(part.trim())?'span':'mark',part);
  el(card,'h3','모델 원응답');
  el(card,'pre',row.body||'출력 없음');
  const table=el(el(card,'div',null,'scroll'),'table');
  heading(table,['상태','전역 기준','기대 구간','제출 구간','양 끝 오차']);
  for(const k of new Set(['start','x',step])){
    const v=row.states[k], expect=truth[k];
    const tr=line(table,[title(k),number(v.base),span(expect),span(v),delta(v,expect)],k===step?'selected':'');
    tr.lastChild.className=v.ok?'ok':'bad';
  }
  const body=el(card,'div');
  el(body,'p','최초 → 첫 편집　기대 변화 '+delta(truth.x,truth.start)+'　제출 변화 '+delta(row.states.x,row.states.start));
  const tag=row.first?'첫 실패　'+title(row.first)+' · '+(why[row.reason]||row.reason):'17상태 모두 통과';
  el(body,'p',(row.envelope==='truncated'?'출력 한도 종료 · ':'')+tag,row.all17?'ok':'bad');
  el(by('messages'),'pre',row.request);
}
function plot(pair,truth,step){
  const out=by('plot');
  out.replaceChildren();
  const head=el(out,'div',null,'bar');
  el(head,'h2',title(step)+' · '+pair[0].axis+'축 위치');
  el(head,'small',inputs(truth.a[step])+'　/　세로선은 세계의 0');
  const samples=pair.flatMap(r=>[[r.intent+' 기대',truth[r.intent][step],'#8295a1'],
                                 [r.intent+' 제출',r.states[step],r.intent==='a'?'#08756b':'#6b619a']]);
  const ends=samples.filter(([,v])=>v.lo!=null).flatMap(([,v])=>[v.lo,v.hi]);
  const left=Math.min(0,...ends), scale=100/(Math.max(0,...ends)-left);
  for(const [label,v,color] of samples){
    const line=el(out,'div',null,'track');
    el(line,'b',label);
    const rail=el(line,'div',null,'rail');
    if(v.lo!=null){
      const fill=el(rail,'div',null,'band');
      Object.assign(fill.style,{left:(v.lo-left)*scale+'%',width:(v.hi-v.lo)*scale+'%',background:color});
      fill.title=span(v)+' mm';
    }
    el(rail,'div',null,'origin').style.left=(-left)*scale+'%';
    el(line,'span',span(v));
  }
}
function render(){
  const {arm,family}=chosen, seed=by('seed').value, step=by('edit').value;
  const pair=['a','b'].map(i=>data.records['f'+family+'-'+i+'-'+seed+'-'+arm]);
  const truth=data.truth[family];
  for(const group of ['arm','family']){
    for(const b of by(group).children) b.setAttribute('aria-pressed',String(chosen[group]===b.dataset.value));
  }
  for(const id of ['comparison','totals','messages','all']) by(id).replaceChildren();
  for(const key of 'ABC'){
    const s=data.arms[key];
    line(by('totals'),[labels[key],s.format_ok,s.initial,s.final,s.moved,s.all17,rate(s.pairs),rate(s.pairs17)],key===arm?'selected':'');
  }
  jump('success','성공',true); jump('failure','실패',false);
  const note=by('input');
  note.replaceChildren();
  el(note,'b',reasons[family-1]);
  el(note,'div','최초　'+inputs(truth.a.start)+'　→　첫 편집　'+inputs(truth.a.x)+'　/　선택　'+inputs(truth.a[step])+'　(mm)');
  pair.forEach((r,i)=>panel(r,truth[r.intent],step,data.briefs[family+pair[1-i].intent].quote));
  plot(pair,truth,step);
  heading(by('all'),['상태','입력',...pair.flatMap(r=>['전역 기준','기대 구간','제출 구간','판정'].map(v=>r.intent+' '+v))]);
  for(const k of data.order){
    line(by('all'),[title(k),inputs(truth.a[k]),...pair.flatMap(r=>{
      const v=r.states[k];
      return [number(v.base),span(truth[r.intent][k]),span(v),v.ok?'통과':v.lo==null?'계산 불가':'실패'];
    })],k===step?'selected':'');
  }
}
render();
"""


def render(data):
    # Evidence is inert JSON. Model text is only shown as plain text.
    payload = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(',', ':')).replace('<', r'\u003c')
    digest = b64encode(sha256(SCRIPT.encode()).digest()).decode()
    return PAGE.replace('@HASH@', digest).replace('@CODE@', SCRIPT).replace('@DATA@', payload)


def main():
    os.umask(0o077)
    if RUN.resolve() != RUN or RUN.stat().st_mode & 0o077:
        raise ValueError('unsafe run directory')

    def read(relative):
        path = RUN / relative
        if path.resolve() != path or not path.is_file():
            raise ValueError('unsafe evidence path')
        return path.read_bytes()

    raw = render(collect(read)).encode()
    with (RUN / 'review.html').open('xb') as stream:
        stream.write(raw)
    print('review.html', len(raw), sha256(raw).hexdigest())


if __name__ == '__main__':
    main()
