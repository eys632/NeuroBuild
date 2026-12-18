// Only inserted into a separate private copy for an offline browser test.
(()=>{
  let result={ok:false};
  try{
    const id=name=>document.getElementById(name);
    const fixture=JSON.parse(id("payload").textContent);
    function ok(value,label){if(!value)throw new Error(label)}
    function select(name,value){
      id(name).value=String(value);
      id(name).dispatchEvent(new Event("change"));
    }
    const click=name=>id(name).click();
    ok(id("family").options.length===12&&id("stage").options.length===17,"controls");
    ok(document.documentElement.scrollWidth<=window.innerWidth+1,"page overflow");
    ok(id("source").innerText.includes(fixture.mock?"모의":"실제"),"source");
    if(!fixture.complete)ok(id("delta").innerText==="미확정","partial primary");
    ok(id("states").rows.length===17,"state matrix");
    const records=new Map(fixture.rows.map(row=>[[row.family,row.intent,row.seed,row.arm].join("-"),row]));
    let comparisons=0,available=0,missing=0,invalid=0,responses=0;
    for(let f=1;f<=12;f++){
      select("family",f);
      ok(id("name").textContent.includes(fixture.scenes[f].name),"scene");
      click("distinct");
      ok(id("stage").value===fixture.specs[f].edit,"distinguishing edit");
      click("home");
      ok(id("stage").value==="home","restore");
      click("start");
      for(const seed of [101,202,303]){
        select("seed",seed);
        for(const intent of ["a","b"]){
          click("intent"+intent);
          ok(id("intent"+intent).textContent.includes(fixture.scenes[f][intent]),"intent");
          for(const arm of "ABCD"){
            click("arm"+arm);
            const key=[f,intent,seed,arm].join("-"),row=records.get(key);
            ok(id("raw").textContent===(row?.verbatim??""),"verbatim "+key);
            ok(id("raw").hidden===!row,"raw visibility");
            ok(id("picked").textContent.includes(arm+"군"),"selected arm");
            if(row)responses++;
          }
          for(const state of fixture.order){
            select("stage",state);
            const strips=new Map([...id("plot").querySelectorAll("[data-strip]")].map(x=>[x.dataset.strip,x.dataset]));
            function band(name,target,split){
              const item=strips.get(name);
              if(!target||target.lo===null){ok(!item,"fabricated geometry "+name);return}
              ok(item&&+item.lo===target.lo&&+item.hi===target.hi&&+item.joint===target.lo+split,"endpoints "+name);
            }
            const goal=fixture.truth[f][intent][state],x=goal.inputs;
            band("기준",{lo:x.S,hi:x.S+x.L},x.U);
            band("기대",goal,x.V);
            for(const arm of "ABCD"){
              const key=[f,intent,seed,arm].join("-");
              const cell=records.get(key)?.official.states[state];
              band(arm+"군",cell,x.V);
              if(!cell)missing++;else if(cell.lo===null)invalid++;else available++;
              comparisons++;
            }
          }
        }
      }
    }
    select("family",1);select("seed",101);click("intenta");
    for(const mode of ["expanded","quoted","official"]){
      select("mode",mode);
      ok(id("note").textContent.includes(mode==="official"?"그대로":"보조"),"diagnostic distinction");
      for(const arm of "ABCD"){
        click("pick"+arm);
        const selected=records.get("1-a-101-"+arm)?.[mode];
        if(selected){
          ok(id("status").textContent.includes(Object.values(selected.states).filter(c=>c.ok).length+"/17"),"grade");
          ok(id("formula").hidden===!selected.format_ok,"formula");
        }
      }
    }
    for(const [jump,loser] of [["gain","A"],["loss","D"]]){
      if(id(jump).disabled)continue;
      click(jump);
      ok(id("arm"+loser).getAttribute("aria-pressed")==="true","failure navigation");
      ok(id("status").parentNode.classList.contains("bad"),"failure state");
    }
    id("states").rows[3].cells[3].querySelector("button").click();
    ok(id("stage").value===fixture.order[3]&&id("pickB").getAttribute("aria-pressed")==="true","matrix selection");
    result={ok:true,comparisons,responses,available,invalid,missing,width:window.innerWidth};
  }catch(error){result.error=String(error)}
  const out=document.createElement("output");
  out.id="check";
  out.textContent=JSON.stringify(result);
  document.body.replaceChildren(out);
})();
