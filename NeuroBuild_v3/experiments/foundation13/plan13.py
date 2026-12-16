"""Serialize questionnaires from public scenes only."""
import paths13
import input13
from scenes13 import SCENES
from schedule13 import schedule, check, SEEDS
from stage10 import require, encode, sha
from live13 import validate, setup
import guard10

LIMITS = dict(load=1,pilot=1,trial=288)


def make_plan():
    slots = schedule()
    audit = dict(orders=check(slots), common=[])
    plan = setup()
    for i in range(0,len(slots),4):
        block = set()
        for slot in slots[i:i+4]:
            a, f, intent = slot['arm'], slot['family'], slot['intent']
            sc = SCENES[f]
            messages = input13.messages(sc, sc[intent], a)
            text = '\n'.join(m['content'] for m in messages)
            require(all(token not in text for token in [*map(str,SEEDS),slot['key'],'시드','군명','평가','정답','s13-']),
                    'hidden label or number')
            require('joint' not in messages[1]['content'] and sc['axis']==slot['axis'] and
                    sc['a' if intent=='b' else 'b'] not in text, 'scene disclosure')
            raw = guard10.packet(messages, slot['seed'])
            plan[slot['key']] = raw
            for tag, menu in zip(('base','align'),input13.menus(a)):
                marker = (tag+'의 허용값: '+menu).encode()+b'\\n'
                require(raw.count(marker)==1, 'unexpected choice list')
                raw = raw.replace(marker, b'')
            block.add(raw)
        require(len(block)==1,'non-menu byte difference')
        audit['common'].append(sha(block.pop()))
    validate(plan)
    return plan, audit
