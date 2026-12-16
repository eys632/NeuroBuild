"""One study 13 session. Inherit the study 11 parallel watcher and shutdown."""
import time
from types import MappingProxyType

import paths13
import dispatch10
import guard10
import live11
from packets import LOAD, PILOT, setup
from schedule13 import schedule

POSTS = 290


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
        guard10.require(root == paths13.RUN/'live' and root.resolve() == root and callable(allowed),
                        'wrong study 13 session')
        validate(plan)
        self.packets = MappingProxyType(dict(plan))
        self._attempted = set()
        self.allowed, self.out = allowed, root/'service'
        self.pending = self.window = self.response = self.active = self.runner = None
        self.sent, self.proofs = set(), {}
        self.posts = 0
        self.kind, self.action, self.cleanup = 'inference', 'study13', None
        self.inv = self.watch = self.proc = self.pidfd = self.owner = None
        self.details = dict(action=self.action, started_wall_ns=time.time_ns())
        self.res = dict(pid=None, returned=False, monitor_ok=False)
        self.open = False

    def _http(self, endpoint, body=None):
        # Capture the attempt before the socket write. On a partial write the
        # inherited POST counter might not advance, but the slot remains spent.
        if body is not None:
            key = self.pending
            guard10.require(endpoint == 'chat' and self.open and key in self.sent
                            and key not in self._attempted and body == self.packets[key]
                            and len(self._attempted) == self.posts < POSTS, 'unreserved or repeated POST')
            self._attempted.add(key)
        return super()._http(endpoint, body)
