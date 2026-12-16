"""Build one single-use plan from the public brief archive. No scoring dependencies."""
import json

import paths12
import briefs10
import input11
import input12 as inp
import guard10
import packets
from schedule12 import schedule, balance
from stage10 import encode, require, sha, source

LIMITS = dict(load=1, pilot=1, trial=108)


def public_fixtures():
    data = {}
    for f in range(1, 7):
        for i in 'ab':
            doc = briefs10.public(f, i)
            data[str(f)+i] = dict(quote=doc['request'], inputs=doc['inputs'])
    order = dict.fromkeys(str(s['family'])+s['intent'] for s in schedule())
    return {k: data[k] for k in order}


def originals():
    folder = paths12.OLD/'frozen'
    old = source(folder/'freeze.json')
    require(sha(old) == 'a800a7aef19c7ecd95d0acdedb8dbe0fdd346d628c89adba518a50c42957062c', 'prior seal')
    public = source(folder/'public.json')
    require(sha(public) == json.loads(old)['files']['public.json'] and public == encode(public_fixtures()),
            'old quote, name or value changed')
    return json.loads(public)


def make_plan(public):
    require(inp.axes == input11.axes and inp.targets == input11.targets, 'changed question')
    slots = schedule()
    audit = dict(order=balance(slots), common=[])
    plan = packets.setup()
    for slot in slots:
        f, i, a = (slot[k] for k in ('family', 'intent', 'arm'))
        doc = public[str(f)+i]
        inputs = dict(doc['inputs'], S=inp.origins[f])
        require(len(inputs) == 3 and inp.lengths[f] in doc['inputs'], 'scene variable')
        msg = inp.messages(doc['quote'], inputs, inp.targets[f], inp.axes[f], inp.frames[f],
                           inp.lengths[f], inp.BASE[a])
        require(msg[1]['content'].startswith('인용된 설계 요구\n'+doc['quote']+'\n인용 끝\n')
                and msg[0]['content'] == inp.RULE+inp.BASE[a], 'original or treatment changed')
        plan[slot['key']] = guard10.packet(msg, slot['seed'])
    require(len(plan) == len(set(plan.values())) == 110, 'duplicate')
    for j in range(0, len(slots), 3):
        # Mask the one already validated, JSON-escaped base instruction on the wire.
        common = set()
        for slot in slots[j:j+3]:
            raw = plan[slot['key']]
            field = encode(inp.BASE[slot['arm']])[1:-1]
            require(raw.count(field) == 1, 'base occurrence')
            common.add(raw.replace(field, b''))
        require(len(common) == 1, 'non-base byte difference')
        audit['common'].append(sha(common.pop()))
    return plan, audit
