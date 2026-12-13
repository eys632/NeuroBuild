"""Source-indexed physical constraints. SI conversion preserves rank, dimension and sign."""
import math,re


METRICS=('displacement','distance','center','size','radius','diameter','height','width','depth',
         'area','volume','gap','unknown')
NUM=r'[+−-]?(?:\d+(?:\.\d+)?|\.\d+)'
RX=re.compile(r'(?<![\w.])(?P<n>\(\s*'+NUM+r'(?:\s*,\s*'+NUM+r'){1,2}\s*\)|'+NUM+r'(?:\s*[×x*]\s*'+NUM+r'){0,2})\s*(?P<u>mm|cm|m|㎜|㎝|미터|㎡|㎥)(?P<d>²|³|\^?[23])?(?![a-zA-Z0-9])',re.I)
UNITS={'mm':.001,'cm':.01,'m':1,'㎜':.001,'㎝':.01,'미터':1,'㎡':1,'㎥':1}
TOL={'m':.0001,'m2':1e-7,'m3':1e-7,'count':0,'text':0}
KIND={'area':'m2','volume':'m3','count':'count','name':'text'}

def quantities(text):
    # Allow quantities directly next to a Korean determiner, never fragments of identifiers.
    rx=re.compile(RX.pattern.replace(r'(?<![\w.])',r'(?<![a-zA-Z0-9_.])'),RX.flags)
    out={}
    for m in rx.finditer(text):
        token='V'+str(len(out))
        unit=m['u'].lower()
        power={'㎡':2,'㎥':3}.get(unit,{'²':2,'³':3,'2':2,'3':3}.get((m['d'] or '').strip('^'),1))
        values=[float(x.replace('−','-'))*(UNITS[unit]**power) for x in re.findall(NUM,m['n'])]
        if not all(map(math.isfinite,values)):raise ValueError('invalid scalar')
        out[token]=dict(token=token,span=list(m.span()),literal=m[0],values=values,unit='m' if power==1 else 'm'+str(power),
                        notation='point' if '(' in m['n'] else ('components' if len(values)>1 else 'scalar'))
    return out

def axis_sign(text):
    hits=list(re.finditer(r'(?<![a-zA-Z])([XYZ])(?![a-zA-Z])\s*축?\s*(음|양|−|-|\+|positive|negative)?',text,re.I))
    match=next((v for v in reversed(hits) if v[2]),hits[-1] if hits else None)
    if not match:return None,None
    sign=(match[2] or '').lower()
    return match[1].upper(),(-1 if sign in ('음','−','-','negative') else (1 if sign else None))

def meaning(quote,start,end,token):
    left=quote[:start]; right=quote[end:]
    if token['notation']=='point':return 'center'
    if token['notation']=='components':return 'size'
    cues={'radius':r'반지름|반경|radius','diameter':r'(?<!반)지름|직경|diameter','width':r'너비|가로|폭|width',
          'depth':r'깊이|세로|depth','height':r'높이|height','area':r'표면적|면적|넓이|area',
          'volume':r'부피|체적|volume','gap':r'간격|이격|clearance|gap'}
    matches=[(m.end(),kind) for kind,p in cues.items() for m in re.finditer(p,left,re.I)]
    if matches:
        last,k=max(matches)
        if len(left)-last<9:return k
    for kind,p in cues.items():
        if re.match(r'^\s*(?:의\s*)?(?:'+p+')',right,re.I):return kind
    if re.search(r'옮|이동|move|translat|shift',quote,re.I):
        return 'displacement' if axis_sign(quote)[0] else 'distance'
    return None

def mk(quote,span,subject,metric,expected,unit,frame='intrinsic',axis=None,**more):
    return dict(quote=quote,span=span,subject=subject,metric=metric,expected=expected,unit=unit,
                frame=frame,axis=axis,tolerance=TOL[unit],tolerance_source='development SI mesh precision; exact text and count',**more)

def bind_requirements(text,parts,numbers,suggestions,slots,perms,items):
    reqs=[]; warnings=[]
    movers=list(dict.fromkeys(v['id'] for v in perms if 'move' in v['fields']))
    names=list(dict.fromkeys(v['id'] for v in perms if 'name' in v['fields']))
    for key,v in numbers.items():
        left,right=v['span']
        p=next((q for q in parts.values() if q['span'][0]<=left and q['span'][1]>=right),None)
        if not p:
            warnings.append('unbound token '+key)
            continue
        quote=p['text']
        cue=meaning(quote,left-p['span'][0],right-p['span'][0],v)
        proposals=[a for a in suggestions if a['token']==key]
        hint=proposals[0] if len(proposals)==1 else {}
        metric=cue or 'unknown'
        axis,sign=axis_sign(quote[:left-p['span'][0]])
        if not axis:axis,sign=axis_sign(quote[right-p['span'][0]:])
        frame='initial_local' if re.search(r'로컬|국소|local\b|객체\s*좌표',quote,re.I) else 'world'
        values=v['values'][:]
        subject=slots.get(hint.get('subject'),hint.get('subject','unresolved'))
        ref=None
        if metric in ('displacement','distance','gap'):
            if len(movers)==1:subject=movers[0]
            elif len(movers)>1:
                names_before=[(m.start(),uid) for uid in movers if items[uid].get('name')
                              for m in re.finditer(re.escape(items[uid]['name']),text[p['span'][0]:left],re.I)]
                if names_before:subject=max(names_before)[1]
                else:warnings.append('ambiguous moving subject '+key)
            if subject not in movers:warnings.append('no authorized moving subject '+key)
            if metric=='gap':
                refs=[s for s in slots.values() if s!=subject]
                if len(refs)==1:ref=refs[0]
                else:warnings.append('ambiguous gap reference '+key)
                axis,sign=axis_sign(text[:right])
            if metric=='displacement' and sign:
                if values[0]<0 and sign>0:warnings.append('conflicting sign '+key)
                else:values=[sign*abs(values[0])]
            if metric=='displacement' and (not axis or (not sign and not v['literal'].startswith(('+','-','−')))):
                warnings.append('direction not established '+key)
        else:
            axis=None
            if not slots or (len(movers)==1 and metric in ('radius','diameter','height','center','size')):
                # Distinguish a requested new solid from resizing an existing editable subject.
                resized={v['id'] for v in perms if 'geometry' in v['fields']}
                if not resized:subject='new'
            if metric in ('radius','diameter','area','volume'):frame='intrinsic'
            if metric=='center':axis='XYZ'[:len(values)]
        if metric=='unknown' or subject=='unresolved' or v['unit']!=KIND.get(metric,'m'):
            warnings.append('unresolved physical dimension or target '+key)
        if len(values)>1 and metric not in ('size','center'):warnings.append('component mismatch '+key)
        reqs.append(mk(quote,p['span'],subject,metric,values,v['unit'],frame,axis,
            token=key,quantity_span=v['span'],literal=v['literal'],reference=ref,direction=sign,proposal=hint))
    # Symbolic property values are read from the same original subject or a named counterpart.
    for p in parts.values():
        q=p['text']
        if re.search(r'교환|맞바|서로\s*바|swap',q,re.I) and re.search(r'이름|명칭|name',q,re.I):
            if len(names)==2:
                for i,s in enumerate(names):
                    reqs.append(mk(q,p['span'],s,'name',items[names[1-i]]['name'],'text',reference=names[1-i]))
            else:warnings.append('exchange lacks two bound existing IDs')
        else:
            m=re.search(r"""(?:이름|명칭|\bname)\s*(?:을|를|만)?\s*["“']?([\w.-]+?)["”']?\s*(?:으)?로(?=\s|바|변|개|설|지|$)""",q,re.I)
            if m:
                bound=[v['id'] for v in perms if 'name' in v['fields'] and v['quote']==q]
                if len(set(bound))==1:reqs.append(mk(q,p['span'],bound[0],'name',m[1],'text'))
                else:warnings.append('unresolved literal name')
        words=dict(zip('한 두 세 네 다섯 여섯 일곱 여덟 아홉 열'.split(),range(1,11)))
        for m in re.finditer(r'(?<![\w.])(\d+|'+'|'.join(words)+r')\s*개(?![가-힣]{2,}구)',q):
            count=int(m[1]) if m[1].isdigit() else words[m[1]]
            reqs.append(mk(q,p['span'],'new','count',count,'count',proxy=True))
    return reqs,warnings

def eq(measured,required):
    if measured is None or measured.get('unit')!=required['unit'] or not measured.get('valid'):return None
    if required['unit']!=KIND.get(required['metric'],'m'):return None
    if any(measured.get(k)!=required.get(k) for k in ('metric','frame','axis','subject','reference')):return None
    if measured.get('origin')!='independent':return None
    a,b=measured.get('value'),required['expected']
    if a is None:return None
    if required['unit'] in ('text','count'):return a==b
    if not isinstance(a,list) or not isinstance(b,list) or len(a)!=len(b):return None
    if not all(type(v) in (float,int) and math.isfinite(v) for v in a+b):return None
    return all(abs(u-v)<=TOL[required['unit']] for u,v in zip(a,b))
