"""Verify the quotation against the previously sealed natural-language packets."""
import json
import re

import paths11
from p02_paths import P01
import briefs10
import input11
import guard10
import packets
import schedule11
from stage10 import encode, require, sha, source, REQUIREMENTS

LIMITS = dict(load=1, pilot=1, trial=144)


def originals():
    folder = P01 / 'phase1/requirements'
    raw = source(folder / 'requirements.json')
    require(sha(raw) == REQUIREMENTS, 'source index changed')
    saved = {}
    for entry in json.loads(raw)['order'][:72]:
        body = source(folder / entry['file'])
        require(len(body) == entry['size'] and sha(body) == entry['sha256'], 'source body changed')
        lane, f, i, seed, arm = entry['key'].split('-')
        doc = briefs10.public(int(f), i)
        text = json.loads(body)['messages'][1]['content']
        require(lane == 'natural' and text == doc['request'] + '\n이미 정의한 입력 ' +
                encode(doc['inputs']).decode() + '\n최종 입체 이름 ' + ', '.join(doc['outputs']),
                'changed public brief')
        saved[f+i] = dict(quote=doc['request'], inputs=doc['inputs'])
    require(len(saved) == 12, 'missing source')
    return saved


def make_plan(public):
    slots = schedule11.schedule()
    audit = dict(order=schedule11.balance(slots), coincident_literals={})
    plan = packets.setup()
    for s in slots:
        name = str(s['family']) + s['intent']
        item = public[name]
        names, vals = tuple(item['inputs']), tuple(item['inputs'].values())
        visible = s['arm'] in 'AB'
        msg = input11.messages(item['quote'], names, vals if visible else None,
                               input11.targets[s['family']], s['axis'], s['arm'] in 'BD')
        user = msg[1]['content']
        require(item['quote'] in user and ('현재 입력값' in user) == visible, 'quote or treatment')
        if not visible:
            numbers = set(re.findall(r'\d+', user))
            audit['coincident_literals'][name] = [n for n, v in zip(names, vals) if str(v) in numbers]
        plan[s['key']] = guard10.packet(msg, s['seed'])
    require(len(plan) == len(set(plan.values())) == sum(LIMITS.values()), 'duplicate packet')
    for j in range(0, len(slots), 4):
        msgs = {s['arm']: json.loads(plan[s['key']])['messages'] for s in slots[j:j+4]}
        for a, b in ('AB', 'CD'):
            require(msgs[a][1] == msgs[b][1], 'question mismatch')
        for a, b in ('AC', 'BD'):
            stripped = re.sub(r'\n현재 입력값 [^\n]+', '', msgs[a][1]['content'])
            require(msgs[a][0] == msgs[b][0] and stripped == msgs[b][1]['content'], 'mask mismatch')
    return plan, audit
