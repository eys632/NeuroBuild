"""Source-only grant and condition extraction. No CAD, model proposal, or evaluation dependency."""
from collections import defaultdict
import re
from experiments.minimal16 import intent as v
from experiments.minimal15 import units as si

has = v.match
FORM = {'rectangular_prism': r'직육면체|cuboid|rectangular solid',
        'vertical_round': r'원기둥|원통|cylind'}
NUMBER = dict(zip('한 두 세 네 다섯 여섯 일곱 여덟 아홉 열'.split(),range(1,11)))
NUMBER.update(하나=1,첫=1)
ORDINAL = re.compile(r'(?<![\w.])('+'|'.join(NUMBER)+r'|\d+)\s*(?:번째|째)')
COUNT = re.compile(r'(?<![\w.])(?:('+'|'.join(NUMBER)+r'|\d+)\s*개(?!구)|(하나)(?=$|[을를만도씩와\s.,])|'
                   r'(한|두|세|네)\s+(?=직육면체|원기둥|원통))')
NAME = re.compile(r"""(?:이름|명칭|name)\s*(?:값)?\s*(?:은|을|를|만)?\s*["“']?([\w.-]+?)["”']?\s*(?:으)?로(?=\s|바|변|개|지|설|$)""", re.I)
SWAP = r'맞바|교환|서로.{0,8}바|swap'
AX = re.compile(r'(?<![a-zA-Z])([+−-]?)\s*([XYZ])(?![a-zA-Z])\s*축?\s*(음|양|−|-|\+|positive|negative)?',re.I)
DIRECTION = r'방향|쪽|side|direction'
LOCAL = r'로컬|국소|초기 축|local\b|객체\s*좌표'
ALIGN = r'중심.{0,8}맞|정렬|align'
GAP = r'간격|이격|clearance|gap|면\s*사이|면에서'
TOP = r'윗면|위쪽|위에 얹|on top'
SAME = r'같은\s*층|동일한?\s*층|same (?:storey|level)'
FLOOR = r'바닥에|바닥\s*위|on the floor'
OTHER = r'다른|나머지|그\s*외|이외|나머진|others?|rest'
PERMIT = v.MAY+r'|(?:겨|꿔|려|어|아|해)도\s*(?:돼|되|좋|괜찮)'
FIELDS = dict(name=r'이름|명칭|name',move=r'위치|이동|옮|좌표|위치|location',
              rotation=r'회전|각도|방향|orientation',geometry=r'크기|형상|모양|shape|size',
              properties=r'속성|property',relations=r'소속|관계|relation')
FIELDS['cut']=v.SIGNS['cut']
QUANTITY = {'center','size','width','depth','height','radius','diameter','area','volume'}


def number(label):
    if label.isdigit():return int(label) if len(label)<6 else 99999
    return NUMBER[label]


def axis(q):
    m=list(AX.finditer(q))
    if not m:return None,None
    hit=m[-1]
    s=(hit[3] or hit[1]).lower()
    return hit[2].upper(),(-1 if s in ('음','−','-','negative') else (1 if s else None))


def citation(c,k):
    return dict(clause=k,quote=c[k]['text'],span=c[k]['span'])


def mentions(q,items):
    """Names are data. Retain repeated mentions and ambiguous names; never break ties by selection order."""
    aliases=defaultdict(set)
    exact=[]
    for uid,item in items.items():
        name=(item.get('name') or '').strip()
        if not name:continue
        exact.extend((m.start(),m.end(),uid)for m in re.finditer(re.escape(name),q,re.I))
        suffix=name.split()[-1]
        if len(suffix)>1 and suffix!=name and not has('바닥|명칭|물체|객체|중심',suffix):
            aliases[suffix].add(uid)
    exact=[(a,b,u)for a,b,u in exact if not any(x<=a and y>=b and y-x>b-a for x,y,_ in exact)]
    matches=list(exact)
    for word,ids in aliases.items():
        for m in re.finditer(r'(?<!\w)'+re.escape(word),q,re.I):
            if not any(m.start()<b and m.end()>a for a,b,_ in exact):
                matches.extend((m.start(),m.end(),u)for u in ids)
    return sorted(matches)


def unique(seq):
    s=set(seq)
    return next(iter(s)) if len(s)==1 else None


def segments(text):
    cs={}
    # Additional coordinated phrases retain their original offsets. Do not split
    # dimensions, names or vector components at decimal points or commas.
    for p in v.parts(text).values():
        for m in re.finditer(r'.+?(?:(?<=하며)\s+|(?<=하고,)\s+|(?<=말고,)\s+|(?<=않고,)\s+|$)',p['text']):
            q=m[0].strip()
            if not q:continue
            start=p['span'][0]+m.start()+len(m[0])-len(m[0].lstrip())
            cs['Q'+str(len(cs))]=dict(text=q,span=[start,start+len(q)])
    return cs


def records(text,items,selection):
    cs=segments(text)
    errors=[]
    if len(set(selection))!=len(selection) or not set(selection)<=items.keys():
        raise ValueError('unknown or repeated selection')
    if not cs:errors.append('empty original')
    slots={uid:'S'+str(i) for i,uid in enumerate(selection)}
    refs={k:mentions(p['text'],items)for k,p in cs.items()}
    actions=[]; limits=[];counts=[];prior=None
    def restrict(k,u,f,mode):
        r=dict(**citation(cs,k),subject=u,field=f,mode=mode,at='initial')
        seen=next((x for x in limits if (x['clause'],x['subject'],x['field'])==(k,u,f)),None)
        if not seen:limits.append(r)
        elif mode=='forbidden':seen['mode']=mode
    for k,p in cs.items():
        q=p['text']
        ids=[u for _,_,u in refs[k]]
        def resolve(pos):
            preceding=[(a,u)for a,b,u in refs[k]if a<pos and not
                       has(r'^(?:을|를|의)?\s*(?:기준|중심에서|에서부터)',q[b:])]
            if preceding:
                if len({u for a,u in preceding})>1:
                    return None
                return unique(u for a,u in preceding if a==preceding[-1][0])
            if has(OTHER,q[:pos]):return None
            if has(r'선택\s*순서|선택한\s*(?:첫|두|세|\d+)\s*번째',q[:pos]):
                o=ORDINAL.search(q[:pos])
                if o and 1<=number(o[1])<=len(selection):return selection[number(o[1])-1]
                return None
            if has(r'그\s*(?:객체|물체|가구|것)|^(?:이름|명칭|IFC\s*name|월드|초기|위치|회전|필요하|바로)',q):
                if prior:return prior
            if len(selection)==1 and not ids and has('선택|selected',q):return selection[0]
            return None
        if has(r'제거|삭제|철거|delete|remove|drop\b',q) and not has(v.NEG,q):
            errors.append('unsupported destructive change '+k)
        protected=re.search(v.KEEP+'|'+v.NEG,q,re.I)
        if protected:
            left=q[:protected.start()]
            scope=left.split('나머지')[0]
            bound=set(u for a,_,u in refs[k] if a<protected.start())
            fields=[f for f,pat in FIELDS.items()if has(pat,scope)]
            # "without renaming" is local; remaining words can request an independent edit.
            if not fields and has(OTHER,left):fields=['other']
            if not fields:fields=['*']
            if not bound and fields!=['*'] and fields!=['other'] and not has(OTHER,left):
                u=resolve(protected.start())
                if u:bound.add(u)
            for uid in sorted(bound or {'original'}):
                for f in fields:restrict(k,uid,f,'preserve')
        for op,pattern in v.SIGNS.items():
            for h in re.finditer(pattern,q,re.I):
                a,b=h.span(); before=q[:a]; after=q[b:]
                if op=='move' and has(r'^\s*(?:할 수 있는|공간|통로|경로|에 필요한)',after):continue
                if op=='create' and (has(v.SIGNS['cut'],q) or
                   (h[0]=='배치' and has(r'재배치|이동|옮겨',q))):continue
                denied=has(r'^(?:은|는|을|를|만|하|해|하진|을\s*하)?\s*(?:없이|없고|하지\s*(?:말|마|않)|'+v.KEEP+'|'+v.NEG+')',after) or has(
                    r'(?:do not|never|without|금지)\s*$',before)
                if op=='create' and h[0] in ('놓고','놓아','배치','올려','두어','place'):
                    if any(x['op']=='create' for x in actions) and not COUNT.search(q):
                        continue
                    if not COUNT.search(q) and not has('새로|신규|새 |new|직육면체|원기둥|원통',q):
                        errors.append('ambiguous addition versus relocation '+k)
                        continue
                if op=='create':targets=['fresh']
                elif op=='name' and has(SWAP,q) and len(selection)==2:targets=selection
                else:targets=[resolve(a)]
                for uid in targets:
                    if denied:
                        restrict(k,uid or 'original',op,'forbidden')
                        continue
                    if uid!='fresh' and uid not in slots:
                        errors.append('unresolved or unselected subject '+k+' '+op)
                        continue
                    if op in ('properties','relations','rotation','geometry'):
                        errors.append('unsupported edit '+k+' '+op)
                        continue
                    optional=has(PERMIT,before.split(',')[-1]+' '+h[0]+after[:10])
                    r=dict(**citation(cs,k),id=uid,subject=slots.get(uid,'fresh'),op=op,
                           mode='optional' if optional else 'required',basis='original phrase and identity')
                    if r not in actions:actions.append(r)
        if unique(ids):prior=unique(ids)
        if any(r['clause']==k and r['op']=='create'for r in actions):
            # Counts are attached to add-clauses. Existing groups and relation participants are not creations.
            for hit in COUNT.finditer(q):
                if has('^씩',q[hit.end():]):errors.append('unresolved distributive count '+k)
                if has(r'의\s*(?:IFC|이름|중심|월드|면)|(?:를|을)?\s*(?:선택|유지|보존)',q[hit.end():hit.end()+12]):continue
                if has(r'(?:선택한|기존)\s*\w*\s*$',q[:hit.start()]) and has('중|가운데|선택',q[hit.end():hit.end()+12]):continue
                start=p['span'][0]
                counts.append(dict(**citation(cs,k),count=number(next(x for x in hit.groups() if x)),
                                   literal=hit[0],quantity_span=[start+hit.start(),start+hit.end()]))
    for a in actions[:]:
        if any(r['subject'] in (a['id'],'original') and r['field'] in (a['op'],'*') and
               (r['subject']!='original' or a['id']!='fresh' or r['field']=='create') and
               (not has(OTHER,r['quote']) or r['subject']==a['id'] or r['field']!='*')
               for r in limits):
            actions.remove(a)
            errors.append('source conflict '+a['clause']+' '+a['subject']+' '+a['op'])
    if not actions:errors.append('no confirmed action')
    return cs,refs,actions,limits,counts,errors


def evidence_of_use(q):
    """The cited noun is NOT a class. A shape alone has no inferred use."""
    result=[('ifc_class',m[0]) for m in re.finditer(r'(?<![a-zA-Z])Ifc[A-Z][A-Za-z0-9_]+',q)]
    for h in re.finditer(r'(?<![\w])([가-힣A-Za-z]{2,}?)(?=\s+(?:(?:한|두|세|네|\d+)\s*개|하나)|[을를]\s*(?:'+v.SIGNS['create']+'))',q):
        noun=h[1]
        if noun not in NUMBER and not has(r'직육면체|원기둥|원통|객체|물체|모양|형태|대상|^Ifc|cuboid|cylind',noun):
            result.append(('purpose',noun))
    return result or [('unspecified','')]


def source(text,items,selection):
    cs,refs,acts,limits,counts,warnings=records(text,items,selection)
    adds=[a['clause']for a in acts if a['op']=='create']
    moves=[a for a in acts if a['op']=='move']
    req=[];uses=[];links={k:[]for k in cs}
    def need(k,metric,subject,expected=True,unit='predicate',frame='world',axis=None,ref=None,
             direction=None,point=None,at='final',mode='required',field=None,also=(),**more):
        c='C'+str(len(req))
        keys=list(dict.fromkeys([k,*also]))
        r=dict(**citation(cs,k),subject=subject,metric=metric,expected=expected,unit=unit,frame=frame,
               axis=axis,reference=ref,direction=direction,point=point,at=at,field=field or metric,mode=mode,
               condition=c,links=keys,tolerance=si.TOL.get(unit,0),
               tolerance_source='research SI precision' if unit.startswith('m') else 'exact match',**more)
        req.append(r)
        for key in keys:links[key].append(c)
        return r
    for a in acts:
        k,u,op,mode=a['clause'],a['id'],a['op'],a['mode']
        q=a['quote']
        if op=='create':
            need(k,'added','assembly',mode=mode)
            if mode=='optional':warnings.append('optional creation needs exercise checks '+k)
        if op=='name':
            if has(SWAP,q) and len(selection)==2:
                b=next(i for i in selection if i!=u)
                need(k,'name',u,items[b].get('name'),'text',ref=b,at='initial',mode=mode)
            elif (m:=NAME.search(q)):
                need(k,'name',u,m[1],'text',mode=mode)
            else:warnings.append('missing name '+k)
        if op=='move':need(k,'translated',u,mode=mode,field='move',at='initial')
        if op=='cut':
            need(k,'through',u,field='void')
            need(k,'linked_subtraction',u,field='void')
            if has('직사각|rectang',q):need(k,'rectangular_section',u,field='void')
            if has('곡선|아치|둥근|arch|curv',q):need(k,'curved_section',u,field='void')
            uses.extend(dict(**citation(cs,k),subject=u,kind=kind,value=value,field='void')
                        for kind,value in evidence_of_use(q))
    for x in limits:
        need(x['clause'],'protected','original',mode=x['mode'],field=x['field'],at='initial',protected_id=x['subject'])

    # Multiple creation clauses with explicit quantities get disjoint ID ranges.
    chosen=defaultdict(list)
    members=[]
    if adds:
        n=sum(r['count']for r in counts)
        if not counts:warnings.append('physical cardinality unspecified')
        elif not 0<n<=6:warnings.append('physical cardinality outside bounded assignment')
        else:
            first=counts[0]
            need(first['clause'],'count','assembly',n,'count',also=[r['clause']for r in counts],
                 operands=counts,literal=first['literal'],quantity_span=first['quantity_span'])
        if 0<n<=6:
            for r in counts:
                for _ in range(r['count']):
                    u='fresh'+str(len(members))
                    members.append(u)
                    chosen[r['clause']].append(u)
        else:members=['fresh0']
    temporary=[dict(id=u,source=[k for k in adds if u in chosen[k]] or adds,
                    identity='one' if counts else 'assembly')for u in members]

    local={};anchors={};directions={};ordinals={};dest={}
    for k,p in cs.items():
        q=p['text']
        ids=[u for _,_,u in refs[k]]
        ordinal=[]
        for m in ORDINAL.finditer(q):
            if has('선택',q[:m.start()]):continue
            j=number(m[1])-1
            if 0<=j<len(members):
                ordinal.append((m.start(),members[j]))
            else:warnings.append('ordinal outside physical set '+k)
        ordinals[k]=ordinal
        moving=[a['id']for a in moves if a['clause']==k]
        if not moving and not members and moves:
            moving=list(dict.fromkeys(a['id']for a in moves))
        if ordinal:targets=[ordinal[0][1]]
        elif moving and k not in adds:targets=moving
        else:targets=chosen[k] or members
        dest[k]=targets
        ref=unique(u for u in ids if u not in targets)
        if len(ordinal)>1:
            first,last=ordinal[:2]
            if has(r'에서|보다|기준|으로부터|부터|from',q[first[0]:last[0]]):
                dest[k]=[last[1]]
                ref=first[1]
            else:ref=last[1]
        if ref:anchors[k]=ref
        local[k]='initial_local' if has(LOCAL,q) else 'world'
        vector=[(ax,sg)for m in AX.finditer(q) for ax,sg in [axis(m[0])] if sg]
        if vector and has(DIRECTION,q) and not any(a['clause']==k for a in moves):
            if len(set(vector))==1:directions[k]=vector[0]
            else:warnings.append('mixed directions '+k)
        if k in adds:
            for kind,val in evidence_of_use(q):
                uses.extend(dict(**citation(cs,k),subject=u,kind=kind,value=val)for u in targets)

    def reference(k,u):
        if anchors.get(k) and anchors[k]!=u:return anchors[k]
        # Carry an anchor only between compatible subjects. Mere selection order is not a binding.
        nearby=unique(a for key,a in anchors.items() if u in dest[key] and a!=u and
                      has(TOP+'|'+DIRECTION+'|'+GAP+'|'+ALIGN+'|'+SAME+'|옆|곁|인접',cs[key]['text']))
        if nearby:return nearby
        if len(members)==2 and u in members and has(r'서로|같은|둘|두\s*물체|두\s*객체',cs[k]['text']):
            return next(i for i in members if i!=u)
        if has(SAME,cs[k]['text']) and u in members:
            mover=unique(a['id']for a in moves)
            if mover:return mover
        if has('선택',cs[k]['text']):return unique(i for i in selection if i!=u)
        return None

    def pair(k,u):
        ref=reference(k,u)
        if not ref or ref==u:warnings.append('missing distinct reference '+k+' '+u)
        return ref

    def vector(k,u):
        if k in directions:return k,*directions[k]
        choices=[other for other in directions if u in dest[other] and reference(k,u)==reference(other,u)]
        if len(choices)==1:return choices[0],*directions[choices[0]]
        return k,None,None

    # Match each number exactly once to an obligation (a shared obligation may have multiple subjects).
    tokens=si.quantities(text)
    quantified=[]
    for label,t in tokens.items():
        a,b=t['span']
        k=next((k for k,p in cs.items() if p['span'][0]<=a and b<=p['span'][1]),None)
        if not k:
            warnings.append('unbound literal '+label)
            continue
        q=cs[k]['text'];start=cs[k]['span'][0]
        left,right=q[:a-start],q[b-start:]
        metric=si.meaning(q,a-start,b-start,t)
        x,sg=axis(left)
        if not x:x,sg=axis(right)
        if t['notation']=='scalar':
            gap=has(GAP,left[-21:]) or has(GAP,right[:8])
            center=has('중심|중앙|center',left[-45:]) and has(r'에서|거리|떨어|사이|방향|offset',left[-35:]+right[:9])
            if gap and metric in (None,'gap','displacement','distance'):metric='gap'
            elif center and metric in (None,'gap','displacement','distance'):metric='relative_delta'
        if not metric or t['unit']!=si.KIND.get(metric,'m'):
            metric='unknown'
            warnings.append('unknown quantity '+label)
        qs=dict(t=t,k=k,metric=metric,axis=x,sg=sg,ids=list(dest[k]),start=a-start,
                literal=t['literal'],quantity_span=t['span'])
        if metric in QUANTITY and ordinals[k]:
            ids=[u for pos,u in ordinals[k]if pos<qs['start']]
            if ids:qs['ids']=[ids[-1]]
        if metric in ('displacement','distance'):
            movers={a['id']for a in moves if a['clause']==k}
            if len(movers)>1:
                u=unique(u for pos,_,u in refs[k] if pos<qs['start'] and u in movers)
                movers={u}if u else set()
            qs['ids']=sorted(movers)
        quantified.append(qs)

    groups=defaultdict(list)
    for z in quantified:
        if len(z['ids'])>1:groups[z['metric'],tuple(z['ids'])].append(z)
    for (metric,ids),batch in groups.items():
        if len(batch)==1:continue
        if len(ids)!=len(batch) or metric not in QUANTITY:
            warnings.append('ambiguous multiplicity '+metric)
            continue
        for z,u in zip(batch,ids):z['ids']=[u]
    for z in quantified:
        t,k,metric=z['t'],z['k'],z['metric']
        q=cs[k]['text']
        if not z['ids']:warnings.append('no subject '+t['token'])
        for u in z['ids']:
            vals=t['values'][:];ref=None;at='final';mode='required'
            frame=local[k];x=sg=point=None;also=[]
            if metric in ('displacement','distance'):
                x,sg=z['axis'],z['sg']
                at='initial';point='origin'
                mode=next(a['mode']for a in moves if a['id']==u and a['clause']==k)
                if metric=='displacement' and not sg and t['literal'][0] in '+-−':
                    sg=1 if t['literal'][0]=='+' else -1
            elif metric=='center':
                point='bottom_center' if has('바닥면|밑면|하단',q) else 'center'
                x='XYZ'[:len(vals)]
            elif metric in ('gap','relative_delta'):
                ref=pair(k,u)
                key,x,sg=vector(k,u)
                x=x or z['axis'];sg=sg or z['sg']
                frame=local[key]
                if key!=k:also=[key]
                if has('초기 위치|이동 전|원래 위치|initial position',q):at='initial'
                if metric=='gap':
                    point='facing'
                    if vals[0]<0:warnings.append('negative clear gap '+k)
                    if vals[0]>0 and has('빈|비워|마주|clear',q):
                        need(k,'clear_facing',u,axis=x,ref=ref,direction=sg,point=point,also=also,frame=frame,at=at)
                else:
                    point='bottom_center' if has('바닥면|밑면|하단',q) else 'center'
                    if x in ('X','Y') and has('방향으로만|축으로만|only',q):
                        need(k,'aligned',u,[0.],'m',frame,'Y'if x=='X'else 'X',ref,point=point,at=at)
            elif metric in ('radius','diameter','area','volume'):frame='intrinsic'
            if metric in ('displacement','relative_delta','gap'):
                if not x or not sg:warnings.append('missing axis or sign '+k)
                if metric!='gap' and sg:
                    if t['literal'][0] in '+−-' and (t['literal'][0]=='+' )!=(sg>0):
                        warnings.append('conflicting signed direction '+k)
                    vals=[sg*abs(vals[0])]
            need(k,metric,u,vals,t['unit'],frame,x,ref,sg,point,at,mode,
                 field='move' if u in selection else metric,also=also,
                 token=t['token'],literal=t['literal'],quantity_span=t['span'])

    for k,p in cs.items():
        q=p['text'];targets=dest[k]
        if not targets:continue
        if members:
            shapes=sorted((m.start(),kind)for kind,pat in FORM.items()for m in re.finditer(pat,q,re.I))
            for idx,(pos,kind) in enumerate(shapes):
                addressed=[u for a,u in ordinals[k] if a<pos]
                subjects=[addressed[-1]]if addressed else targets
                if len(shapes)>1 and not addressed:
                    if len(targets)==len(shapes):subjects=[targets[idx]]
                    else:warnings.append('ambiguous shape multiplicity '+k)
                for u in subjects:
                    if u in members:need(k,kind,u)
            if has('이어지|맞닿|연결|접합|connect|join',q) and not has(TOP,q):need(k,'connected','assembly')
            if has(r'ㄱ\s*자|직각.{0,10}꺾|right.angle',q):need(k,'orthogonal_turn','assembly')
            elif has(r'자형|자\s*모양|형태|모양',q) and not shapes:warnings.append('unresolved form '+k)
            if has('통행|지나갈|통로|이동할|보행|passage|walk',q):need(k,'free_space','assembly')
            if has('앉|사용할 수|sitting',q):need(k,'use_unverified','assembly')
        for u in targets:
            if has(FLOOR,q):need(k,'floor_contact',u,point='bottom')
            if has(TOP,q):
                b=pair(k,u)
                need(k,'top_support',u,ref=b,point='bottom',reference_point='top')
                if has('중앙|중심|한가운데|center|middle',q):
                    need(k,'centered_on',u,ref=b,point='bottom_center',reference_point='top_center')
            if has(SAME,q):
                need(k,'same_storey',u,ref=pair(k,u))
            if has(ALIGN,q):
                m=re.findall(r'([XYZ])\s*축?\s*(?:의\s*)?중심',q,re.I)
                x=m[-1].upper() if m else axis(q)[0]
                if not x:warnings.append('unbound alignment axis '+k)
                need(k,'aligned',u,[0.],'m',local[k],x,pair(k,u),point='center')
            if k in directions and not any(r['metric']=='relative_delta'and r['subject']==u and k in r['links']for r in req):
                x,sg=directions[k]
                need(k,'relative_side',u,axis=x,direction=sg,ref=pair(k,u),frame=local[k],point='facing')
            if has(r'옆|곁|인접|beside|adjacent',q) and not any(
                 r['metric']=='gap' and r['subject']==u and r['reference']==reference(k,u)for r in req):
                need(k,'adjacent',u,ref=pair(k,u))
    for k in cs:
        if not links[k]:warnings.append('unlinked instruction '+k)
    for op in moves:
        if not any(r['metric']in ('gap','displacement','distance','center','relative_delta') and
                   r['subject']==op['id'] for r in req):
            warnings.append('unbound move '+op['clause'])
    for u in members:
        if not any(r['subject']==u and r['metric'] in FORM for r in req) and not any(
                r['metric']=='orthogonal_turn'for r in req):warnings.append('unverified form '+u)
    for t in tokens.values():
        if not any(r.get('token')==t['token']for r in req):
            warnings.append('unlinked SI value '+t['token'])
    # Bare numbers can be outside supported quantity syntax; exclude names and source-bound counts.
    consumed=[x['span']for x in tokens.values()]+[x['quantity_span']for x in counts]
    consumed.extend(list(m.span()) for m in ORDINAL.finditer(text))
    consumed.extend(list(m.span(1)) for m in NAME.finditer(text))
    for k,ms in refs.items():
        start=cs[k]['span'][0]
        consumed.extend([start+a,start+b]for a,b,_ in ms)
    for m in re.finditer(r'(?<![A-Za-z0-9_])\d+(?:\.\d+)?',text):
        if not any(a<=m.start()<b for a,b in consumed):warnings.append('unclassified numeral at '+str(m.start()))
    # Disallow contradictory exact values for one operand, even if both are quoted.
    operands=defaultdict(list)
    for r in req:
        if r['unit'] not in ('m','m2','m3','text'):continue
        operands[tuple(r[key]for key in ('subject','metric','axis','frame','reference','at','point'))].append(r)
    for same in operands.values():
        if any(r['expected']!=same[0]['expected'] for r in same):
            warnings.append('conflicting values '+','.join(x['condition']for x in same))
    perms=[dict(id=a['id'],role=a['op'],fields=['void' if a['op']=='cut' else a['op']],
                **citation(cs,a['clause']),mode=a['mode'],status='bound')for a in acts if a['op']!='create']
    objects=[dict(id=u,required=[o['op']for o in acts if o['id']==u and o['mode']=='required'],
                  optional=[o['op']for o in acts if o['id']==u and o['mode']=='optional'],
                  anchors=[r['condition']for r in req if r['reference']==u],
                  protected_default=True)for u in selection]
    return dict(clauses=cs,operations=acts,permissions=perms,requirements=req,temporary=temporary,objects=objects,
                links=links,uses=uses,restrictions=limits,additions='yes' if adds else 'no',
                declined=[[x['clause'],x['field']]for x in limits if x['mode']=='forbidden'],
                protected_clauses=list(dict.fromkeys(x['clause']for x in limits)),
                warnings=list(dict.fromkeys(warnings)),quantities=tokens)
