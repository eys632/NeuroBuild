"""Additional fail-closed guard for blinded research. Cannot grant an edit or turn a hold into a pass."""
import re
from .intent import SIGNS,NEG,KEEP,parts,match
from .invariants import validate

def exclusions(text):
    """Flag competing instructions before any design. Conservative even if two subjects might differ."""
    asked=set()
    refused=set()
    reasons=[]
    for p in parts(text).values():
        q=p['text']
        for op,pattern in SIGNS.items():
            for a in re.finditer(pattern,q,re.I):
                if match(NEG,a[0]+q[a.end():a.end()+15]) or match(r'(?:do not|never|without|금지)\s*$',q[:a.start()]):
                    refused.add(op)
                elif match(r'^(?:은|는|을|를|만)?\s*(?:'+KEEP+r')',q[a.end():]):
                    refused.add(op)
                else:asked.add(op)
        if match(KEEP,q) and not match('나머지|그 외|다른',q):
            for op,word in (('move','위치|이동'),('name','명칭|이름'),('rotation','회전')):
                if match(word,q):refused.add(op)
        if match(r'(?:겨|꿔|려|어|아|해)도\s*(?:돼|되|좋)|해도 괜찮',q):
            reasons.append('optional wording requires explicit clarification')
    return reasons+['unresolved competing instruction '+s for s in sorted(asked&refused)]

def enforce(text,record=None,source=None,live=False,selected=None):
    warnings=exclusions(text)
    if warnings:raise ValueError(warnings)
    if record is not None:
        validate(record['measurement'],source=source,candidate=record['candidate_sha256'],selected=selected,live=live)
    return True

def link(scope,text,selected,record,item):
    from . import verifier,intent
    if not intent.valid(scope,text,selected,record['input_sha256']):
        raise ValueError('different sealed original request')
    expected=verifier.assess(scope,record)[-1]
    actual=item['binding']
    if any(actual[k]!=expected[k] for k in ('checks','base','candidate','rights','passed')):
        raise ValueError('stale operand, verdict or candidate')
    if item['effective']=='finish' and (not expected['passed'] or actual['warnings'] or
        item['action']!='finish' or item['violations'] or intent.classify({'intent':scope})['blocked']):
        raise ValueError('divergent control decision')
    return True
