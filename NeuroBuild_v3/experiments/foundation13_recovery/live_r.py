"""One suffix session. No entry point outside the authorized collector."""
import time
from types import MappingProxyType

from paths_r import LIVE
from plan_r import LOAD, PILOT, POSTS, validate
from monitor_r import Inventory
import device
import live13
import local


class Live(live13.Live):
    def __init__(self, root, allowed, plan):
        # The original constructor is tied to the closed run and full plan.
        device.require(root == LIVE and root.resolve() == root and callable(allowed), 'wrong recovery session')
        validate(plan)
        device.require(len(plan) == POSTS == 195 and list(plan)[:2] == [live13.LOAD, live13.PILOT],
                       'recovery budget or setup')
        self.packets = MappingProxyType(dict(plan))
        self._attempted = set()
        self.allowed, self.out = allowed, root/'service'
        self.pending = self.window = self.response = self.active = self.runner = None
        self.sent, self.proofs = set(), {}
        self.posts = 0
        self.kind, self.action, self.cleanup = 'inference', 'study13-recovery', None
        self.inv = self.watch = self.proc = self.pidfd = self.owner = None
        self.details = dict(action=self.action, started_wall_ns=time.time_ns())
        self.res = dict(pid=None, returned=False, monitor_ok=False)
        self.open = False

    def _phase(self):
        if self.watch is None:
            return 'startup'
        if self.watch.phase == 'release':
            return 'release'
        if self.pending is not None:
            return {LOAD: 'preload', PILOT: 'pilot'}.get(self.pending, 'trial')
        return self.watch.phase

    def begin(self):
        # jobs.Run.begin constructs its own Inventory. Inject only the recording
        # subclass here, retaining the original watcher and all its checks.
        device.require(self.uid == self.approved_host['uid'], 'configured GPU changed')
        self.inv = Inventory(self.out, self._phase)
        self.watch = self.watch_class(self.inv, self.uid, self.out)
        device.require(self.watch.index == self.approved_host['card']['index'], 'physical index changed')
        self.res['index'] = self.watch.index
        self.details['initial'] = self.watch.initial
        device.require(self.cfg['peer_uuid'] in self.watch.initial, 'identity_lost')
        device.require(not self.watch.initial[self.uid]['compute'], 'foreign_compute')
        device.require(local.listener() is None, 'port_conflict')
        self.watch.start()
        self.env = local.environment(self.out, self.cfg, self.watch.index, self.kind == 'inference')
        local.save(self.out/'begin.json', self.details)

    def _authorized(self):
        super()._authorized()
        if self.inv is not None:
            device.require(self.inv.failure is None, 'device_query_error')

    def _http(self, endpoint, body=None):
        if body is not None:
            self._authorized()
            device.require(self.posts < POSTS == len(self.packets), 'recovery POST limit')
        return super()._http(endpoint, body)

    def _release_record(self):
        # The inherited close path always runs owned-child shutdown, watcher
        # finalization and NVML shutdown before writing this evidence.
        result = super()._release_record()
        watch = self.watch
        service_exited = self.proc is not None and self.proc.poll() is not None
        pins_exited = bool(watch and watch.known and set(watch.known) == set(watch.bound) == watch.dead
                           and not watch.draining)
        try:
            port_free = local.listener() is None
        except Exception:
            port_free = None
        failure = self.inv.failure if self.inv is not None else None
        result.update(service_exited=service_exited, pins_exited=pins_exited, port_free=port_free,
                      nvml_failure=failure)
        result['returned'] = bool(result['returned'] and service_exited and pins_exited and port_free)
        if failure is not None:
            result['monitor_ok'] = False
            result['monitor_error'] = result['monitor_error'] or 'device_query_error'
        return result
