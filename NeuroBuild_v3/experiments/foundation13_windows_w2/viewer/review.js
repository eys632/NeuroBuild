"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse($("payload").textContent);
const {scenes,specs,truth,order,rows,complete,mock}=data;
const arms=[..."ABCD"], seeds=[101,202,303], families=Object.keys(scenes);
const names=["외곽점·중심","기준 내부 면 추가","대상 내부 면 추가","양쪽 내부 면 추가"];
const dims={S:"기준 시작",L:"기준 길이",U:"기준 면 거리",K:"대상 길이",V:"대상 면 거리"};
const memo=new Map(rows.map(r=>[[r.family,r.intent,r.seed,r.arm].join("/"),r]));
const get=(f,i,s,a)=>memo.get([f,i,s,a].join("/"));
const measurement=(f,i,s,a)=>get(f,i,s,a)?.[$("mode").value];
let arm="A", intent="a";
function el(tag,value,cls){
  const x=document.createElement(tag);
  if(value!==undefined)x.textContent=value;
  if(cls)x.className=cls;
  return x;
}
function put(id,value,cls){
  const node=$(id);node.textContent=value;
  if(cls!==undefined)node.className=cls;
}
function press(node,yes){node.setAttribute("aria-pressed",String(yes))}
function option(id,value,label){
  const x=el("option",label);x.value=value;$(id).append(x);
}
function btn(label,run){
  const b=el("button",label);b.onclick=run;
  return b;
}
const pad=n=>String(n).padStart(2,"0");
const num=x=>Number.isFinite(x)?String(x):"—";
const signed=x=>x>0?"+"+num(x):num(x);
const range=x=>num(x.lo)+" ~ "+num(x.hi);
const ready=v=>Number.isFinite(v?.lo)&&Number.isFinite(v?.hi);
const err=(v,w)=>[signed(v.lo-w.lo),signed(v.hi-w.hi)];
const tone=ok=>ok==null?"none":ok?"good":"bad";
const verdict=g=>!g?"미확정":g.final?"통과":"실패";
function pair(f,s,a){
  const g=measurement(f,"a",s,a),h=measurement(f,"b",s,a);
  return g&&h?g.final&&h.final:null;
}
function stageLabel(k){
  const label=k==="start"?"최초":k==="all"?"전체 편집":k==="home"?"원상 복귀":
    k.startsWith("restore_")?k.slice(-1)+" 복귀":
    k.startsWith("reverse_")?k.slice(-1)+" 반대 편집":k+" 편집";
  return pad(order.indexOf(k)+1)+"　"+label;
}
function stateLabel(v,g){
  return !v?"미확정":v.ok?"위치 일치":ready(v)?"위치 불일치":g.format_ok?"계산 불가":"형식 실패";
}
function reason(r,g){
  if(!g)return "확정 응답이 없어 계산 결과를 표시하지 않습니다.";
  if(r.envelope==="truncated")return "생성 길이 제한으로 중단된 응답입니다.";
  const text={
    "syntax: unknown base":"허용되지 않은 기준점",
    "syntax: unknown alignment":"허용되지 않은 대상점",
    "syntax: invalid JSON":"JSON 문법 오류",
    "lo+hi":"작은 끝과 큰 끝이 모두 허용오차를 벗어났습니다.",
    "lo":"작은 끝이 허용오차를 벗어났습니다.",
    "hi":"큰 끝이 허용오차를 벗어났습니다."
  }[g.reason];
  return [text,g.reason].filter(Boolean).join(" · ");
}
function relation(e){
  if(!e)return "해석 가능한 관계 없음";
  const faces={"world.zero":"세계 원점","frame.min":"기준 작은 끝","frame.max":"기준 큰 끝",
    "frame.center":"기준 중심","frame.joint":"기준 내부 면",
    min:"대상 작은 끝",center:"대상 중심",max:"대상 큰 끝",joint:"대상 내부 면"};
  return faces[e.base]+" → "+faces[e.align];
}
function headline(){
  const mode=$("mode").value;
  const marker=(mock?"모의 자료 · 실제 성적 아님":"실제 모델")+
    (complete?" · 전량 확정":" · 중단 · 주 지표 미확정");
  put("source",marker+"　"+rows.length+" / 288",mock||!complete?"warn":"");
  const scores={};
  for(const a of arms){
    const list=rows.filter(r=>r.arm===a).map(r=>r[mode]);
    const paired=families.flatMap(f=>seeds.map(s=>pair(f,s,a))).filter(v=>v!==null);
    const n=paired.length,wins=paired.filter(Boolean).length;
    scores[a]=wins;
    const b=$("arm"+a);
    b.querySelector("strong").textContent=n?wins+" / "+n+"쌍":"—";
    b.querySelector("em").style.width=(n?100*wins/n:0)+"%";
    b.querySelector("small").textContent=list.length?
      "형식 "+list.filter(g=>g.format_ok).length+"　·　최초 "+list.filter(g=>g.initial).length+
      "　·　전 상태 "+list.filter(g=>g.final).length+"/"+list.length:"확정된 요청 없음";
  }
  put("metricLabel",(mock?"모의 ":mode==="official"?"":"보조 ")+"두 의도 동시 성공률 D − A");
  const delta=100*(scores.D-scores.A)/36;
  put("delta",complete?((delta>0?"+":"")+delta.toFixed(2)+"%p"):"미확정");
  const notes={official:"제출 그대로 채점했습니다.",
    quoted:"보조 분석입니다. 거리식의 큰따옴표만 보완해 다시 채점했습니다.",
    expanded:"보조 분석입니다. 원응답을 유지하고 모든 군에 D의 허용 목록을 적용했습니다."};
  put("note",notes[mode]+(complete?
    " 각 군은 72개 요청, 36쌍입니다. 회복과 손실은 A와 D를 비교합니다.":
    " 확정된 요청과 두 응답이 모두 있는 쌍만 보여 줍니다. 미확정 항목은 실패로 세지 않습니다."),
    mode==="official"&&complete?"":"alert");
  for(const key of ["gain","loss"]){
    const total=matches(key==="gain").length;
    $(key).disabled=!total||!complete;
    put(key,(key==="gain"?"D 회복":"D 손실")+(complete?" "+total+"쌍 →":" 미확정"));
  }
}
function matches(gain){
  return families.flatMap(f=>seeds.map(s=>[f,s])).filter(([f,s])=>
      pair(f,s,"A")===!gain&&pair(f,s,"D")===gain);
}
function jump(gain){
  const list=matches(gain);
  if(!list.length||!complete)return;
  const current=list.findIndex(([f,s])=>f===$("family").value&&s===+$("seed").value);
  const [f,s]=list[(current+1)%list.length];
  $("family").value=f;$("seed").value=s;
  arm=gain?"A":"D";
  intent=["a","b"].find(i=>!measurement(f,i,s,arm).final);
  show(measurement(f,intent,s,arm).first);
}
function plot(x,w,cells,axis){
  const svg=$("plot"),ink="#253d5c",muted="#576981",green="#007260",red="#b7361e",blue="#244bc8";
  svg.replaceChildren();
  function mark(tag,attrs,text){
    const shape=document.createElementNS(svg.namespaceURI,tag);
    for(const [k,v] of Object.entries(attrs))shape.setAttribute(k,v);
    if(text!==undefined)shape.textContent=text;
    svg.append(shape);
    return shape;
  }
  const line=(x1,y1,x2,y2,stroke,width=1,dash="none")=>mark("line",{x1,y1,x2,y2,stroke,"stroke-width":width,"stroke-dasharray":dash});
  const text=(x,y,v,fill=ink,anchor="start",weight=600,size=14)=>mark("text",{x,y,fill,"font-size":size,"text-anchor":anchor,"font-weight":weight},v);
  const rect=(x,y,width,height,fill)=>mark("rect",{x,y,width,height,fill});
  const all=[0,x.S,x.S+x.L,w.lo,w.hi,...cells.filter(ready).flatMap(v=>[v.lo,v.hi,v.base])];
  const min=Math.min(...all),max=Math.max(...all),span=max-min;
  const left=92,right=632,px=t=>left+(right-left)*(t-min)/span;
  const y=n=>59+n*47;
  rect(6,y(arms.indexOf(arm)+2)-20,798,40,"#edf2ff").setAttribute("rx",6);
  const unit=10**Math.floor(Math.log10(span/5));
  const tick=[1,2,5,10].map(n=>n*unit).find(n=>n>=span/6);
  for(let j=Math.ceil(min/tick);j<=Math.floor(max/tick);j++){
    const pos=px(j*tick);
    line(pos,31,pos,316,j?"#e0e7ee":"#a2b3c4",1,j?"none":"3 3");
    text(pos,22,num(j*tick),muted,"middle",500,13);
  }
  text(14,22,"+"+axis+" →",muted);
  text(790,22,"양 끝 (mm)",muted,"end",500,13);
  function band(n,id,v,first,shade,color){
    const height=20,middle=y(n),a=px(v.lo),b=px(v.hi),joint=px(v.lo+first);
    text(14,middle+5,id,color,"start",700,15);
    const group=mark("g",{"data-strip":id,"data-lo":v.lo,"data-hi":v.hi,"data-joint":v.lo+first});
    const title=document.createElementNS(svg.namespaceURI,"title");
    title.textContent=id+"　작은 끝 "+num(v.lo)+" · 내부 면 "+num(v.lo+first)+" · 큰 끝 "+num(v.hi)+" mm";
    group.append(title);
    for(const [l,r,opacity] of [[a,joint,.72],[joint,b,.27]]){
      const part=rect(l,middle-height/2,Math.max(0,r-l),height,shade);
      part.setAttribute("opacity",opacity);group.append(part);
    }
    for(const pos of [a,b])group.append(line(pos,middle-11,pos,middle+11,color,2));
    group.append(line(joint,middle-13,joint,middle+13,"#122842",2.7));
    if(n>=2&&!v.ok)group.append(line(a,middle+14,b,middle+14,red,2));
    const readout=range(v);
    text(790,middle+5,readout,color,"end",600,readout.length>19?10:14);
  }
  band(0,"기준",{lo:x.S,hi:x.S+x.L},x.U,"#6c8aaa",ink);
  band(1,"기대",w,x.V,"#1caa8e",green);
  for(const pos of [px(w.lo),px(w.hi)])line(pos,y(1)+13,pos,316,green,1.4,"4 4");
  const descriptions=[];
  cells.forEach((v,index)=>{
    const n=index+2,id=arms[index]+"군";
    if(ready(v))band(n,id,v,x.V,v.ok?"#557fe0":"#f28a61",v.ok?blue:red);
    else{
      text(14,y(n)+5,id,muted);
      text(790,y(n)+5,v?"계산 결과 없음":"미확정",muted,"end",500);
    }
    descriptions.push(id+" "+(ready(v)?range(v):v?"계산 결과 없음":"미확정"));
  });
  const selected=cells[arms.indexOf(arm)];
  if(ready(selected)){
    const target={min:selected.lo,max:selected.hi,center:(selected.lo+selected.hi)/2,joint:selected.lo+x.V};
    for(const [z,h] of [[selected.base,y(0)],[target[selected.align],y(arms.indexOf(arm)+2)]]){
      const a=px(z);
      mark("polygon",{points:[[a-7,h],[a,h-7],[a+7,h],[a,h+7]].map(p=>p.join(",")).join(" "),
        fill:blue,stroke:"white","stroke-width":1.5});
    }
  }
  text(14,330,"내부 면 좌표",muted,"start",500,13);
  text(112,330,"기준 "+num(x.S+x.U)+"　·　기대 "+num(w.lo+x.V)+"　·　"+arm+"군 "+
       (ready(selected)?num(selected.lo+x.V):"—")+" mm",ink,"start",600,13);
  svg.setAttribute("aria-label",axis+"축 기준 "+range({lo:x.S,hi:x.S+x.L})+" · 기대 "+range(w)+" · "+descriptions.join(" · "));
}
function inspect(f,s,k,w,r,g){
  const v=g?.states[k],e=g?.format_ok?g.expression:null,spec=specs[f][intent];
  const both=pair(f,s,arm),count=g?order.filter(key=>g.states[key].ok).length:0;
  put("picked",arm+"군　·　의도 "+intent.toUpperCase()+"　·　"+s);
  put("pair",both==null?"쌍 미확정":both?"쌍 통과":"쌍 실패","tag "+tone(both));
  $("feedback").className=tone(v?.ok);
  put("status",stateLabel(v,g)+(g?"　·　"+count+"/17개 상태 통과":""));
  put("summary",!g?"확정 응답이 없습니다.":g.final?"편집과 복귀에서 두 끝이 모두 일치합니다.":
      "첫 실패　"+stageLabel(g.first)+"　·　"+reason(r,g));
  $("values").replaceChildren();
  const values=[["좌표 (mm)","작은 끝","큰 끝"],["기대",num(w.lo),num(w.hi)],
    ["제출",num(v?.lo),num(v?.hi)],["오차",...(ready(v)?err(v,w):["—","—"])]];
  for(const [n,fields] of values.entries())fields.forEach((value,c)=>{
    const bad=n===3&&c&&ready(v)&&!(c===1?v.lo_ok:v.hi_ok);
    $("values").append(el(c?"dd":"dt",value,bad?"bad":""));
  });
  put("want",relation(spec)+"　"+signed(spec.offset)+" mm");
  put("relation",!r?"미확정":relation(e)+(ready(v)?"　"+signed(v.offset)+" mm":""));
  $("formula").hidden=!e;
  put("formula",e?e.base+" → "+e.align+"\noffset = "+String(e.offset):"");
  const diag=g?.diagnosis;
  put("diagnosis",!diag?"":diag.alternate?"다른 선택과 거리식으로 모든 위치를 맞췄습니다.":
    diag.doubled?.length?"중복 보정 징후가 있는 치수　"+diag.doubled.join(", "):
    diag.edit_loss?"최초 위치는 맞았지만 편집 후 유지되지 않았습니다.":"");
  put("why",!g?reason(r,g):g.final?"":g.reason?.startsWith("syntax: unknown")&&r.expanded.final?
    "이 원응답은 공통 D 목록을 적용하면 전 상태를 통과합니다.":"");
  $("jumpFirst").hidden=!g?.first;
  $("jumpFirst").onclick=()=>show(g.first);
  put("rawLabel",mock?"모의 응답":"모델 원응답");
  $("raw").hidden=!r;
  put("raw",r?.verbatim??"");
  $("correction").hidden=!r||$("mode").value!=="quoted"||r.raw===r.body;
  put("quoted",r?.body??"");
  put("usage",r?"입력 "+num(r.tokens_in)+" · 출력 "+num(r.tokens_out)+" 토큰　·　"+
      (Number.isFinite(r.latency_ms)?(r.latency_ms/1000).toFixed(2)+"초":"시간 미측정"):"");
}
function matrix(f,i,s,k,t){
  $("states").replaceChildren();
  for(const state of order){
    const tr=el("tr",undefined,state===k?"current":"");
    const button=btn(stageLabel(state),()=>show(state));
    const th=el("td");th.append(button);
    tr.append(th,el("td",range(t[state])));
    for(const a of arms){
      const g=measurement(f,i,s,a),v=g?.states[state];
      const label=ready(v)?err(v,t[state]).join(" / "):stateLabel(v,g);
      const cell=btn(label,()=>{arm=a;show(state)});
      cell.className=tone(v?.ok);
      cell.title=a+"군　"+stageLabel(state)+"　"+stateLabel(v,g);
      cell.setAttribute("aria-label",cell.title+"　"+label);
      press(cell,a===arm&&state===k);
      const td=el("td");td.append(cell);tr.append(td);
    }
    $("states").append(tr);
  }
}
function show(k){
  $("stage").value=k;draw();
}
function draw(){
  const f=$("family").value,s=+$("seed").value,k=$("stage").value;
  const scene=scenes[f],t=truth[f][intent],w=t[k],x=w.inputs,other=intent==="a"?"b":"a";
  const g=measurement(f,intent,s,arm),r=get(f,intent,s,arm);
  put("name",pad(f)+"　"+scene.name);
  put("axis",scene.axis+"축　·　"+scene.direction+"　·　mm");
  put("scene",scene.description);
  for(const a of arms){
    press($("arm"+a),a===arm);press($("pick"+a),a===arm);
  }
  for(const i of ["a","b"]){
    const b=$("intent"+i);press(b,i===intent);
    b.replaceChildren(el("b","의도 "+i.toUpperCase()+"　·　"+arm+"군 전 상태 "+verdict(measurement(f,i,s,arm))),
      el("span",scene[i]));
  }
  put("distinct","의도 구별 "+specs[f].edit);
  press($("distinct"),k===specs[f].edit);press($("start"),k==="start");press($("home"),k==="home");
  $("dims").replaceChildren();
  for(const [key,name] of Object.entries(dims)){
    const initial=t.start.inputs[key],value=x[key];
    const box=el("div",undefined,initial===value?"":"changed");
    box.append(el("small",key+" · "+name),el("b",(initial===value?"":num(initial)+" → ")+num(value)));
    $("dims").append(box);
  }
  plot(x,w,arms.map(a=>measurement(f,intent,s,a)?.states[k]),scene.axis);
  const b=truth[f][other][k];
  put("gap","의도 "+other.toUpperCase()+"의 기대 구간 "+range(b)+" mm　·　선택 의도의 시작점 차이 "+signed(w.lo-b.lo)+" mm");
  $("faces").replaceChildren();
  for(const [key,name] of [["frame","기준 구조"],["target","대상 구조"]]){
    const line=el("div");line.append(el("b",name),el("span",scene[key]+"　·　내부 면은 "+scene[key+"_face"]+"입니다."));
    $("faces").append(line);
  }
  inspect(f,s,k,w,r,g);
  matrix(f,intent,s,k,t);
}
for(const [i,a] of arms.entries()){
  const choose=()=>{arm=a;draw()};
  const b=btn("",choose);b.id="arm"+a;
  const head=el("span",undefined,"line"),bar=el("i");
  head.append(el("b",a+"　"+names[i]),el("strong"));bar.append(el("em"));
  b.append(head,bar,el("small"));$("arms").append(b);
  const pick=btn(a,choose);pick.id="pick"+a;$("choice").append(pick);
}
for(const i of ["a","b"]){
  const b=btn("",()=>{intent=i;draw()});b.id="intent"+i;$("intents").append(b);
}
for(const f of families)option("family",f,pad(f)+" · "+scenes[f].name);
for(const k of order)option("stage",k,stageLabel(k));
$("family").onchange=()=>show("start");
$("mode").onchange=()=>{headline();draw()};
$("stage").onchange=$("seed").onchange=draw;
$("home").onclick=()=>show("home");
$("start").onclick=()=>show("start");
$("distinct").onclick=()=>show(specs[$("family").value].edit);
$("gain").onclick=()=>jump(true);
$("loss").onclick=()=>jump(false);
headline();
show("start");
