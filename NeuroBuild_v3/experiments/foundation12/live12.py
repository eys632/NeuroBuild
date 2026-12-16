"""One study 12 session. Inherit the study 11 parallel watcher and shutdown."""
import time

import paths12
import dispatch10
import guard10
import live11
from packets import LOAD, PILOT, setup
from schedule12 import schedule

POSTS = 110


def validate(plan):
    """Check order, setup, model and the exact non-streaming envelope offline."""
    slots = schedule()
    require = guard10.require
    require(len(slots) == POSTS-2 and list(plan) == [LOAD, PILOT, *(s['key'] for s in slots)],
            'wrong study order or budget')
    require(all(plan[k] == v for k, v in setup().items()), 'changed setup')
    require(len(set(plan.values())) == POSTS, 'duplicate packet')
    for slot in slots:
        raw = plan[slot['key']]
        require(type(raw) is bytes and 0 < len(raw) <= 32768, 'invalid envelope')
        messages = dispatch10._loads(raw)['messages']
        require(type(messages) is list and len(messages) == 2
                and all(set(m) == {'role', 'content'} and m['role'] == role
                        and type(m['content']) is str and m['content'].strip()
                        for m, role in zip(messages, ('system', 'user')))
                and sum(len(m['content'].encode()) for m in messages) + 256 + 2048 < 16384
                and guard10.packet(messages, slot['seed']) == raw, 'message or options changed')


class Live(live11.Live):
    def __init__(self, root, allowed, plan):
        # The inherited constructor pins study 11's exact directory and budget.
        # Bind these explicitly here without modifying any imported globals.
        guard10.require(root == paths12.RUN/'live' and root.resolve() == root and callable(allowed),
                        'wrong study 12 session')
        validate(plan)
        self.packets = dict(plan)
        self.allowed, self.out = allowed, root/'service'
        self.pending = self.window = self.response = self.active = self.runner = None
        self.sent, self.proofs = set(), {}
        self.posts = 0
        self.kind, self.action, self.cleanup = 'inference', 'study12', None
        self.inv = self.watch = self.proc = self.pidfd = self.owner = None
        self.details = dict(action=self.action, started_wall_ns=time.time_ns())
        self.res = dict(pid=None, returned=False, monitor_ok=False)
        self.open = False
