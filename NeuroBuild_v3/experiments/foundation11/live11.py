"""One study 11 service under the caller's GPU lock and durable reservations.

Keep the p02 preload boundary, per-request identity checks, one-shot socket,
pilot evidence and pidfd teardown. Only the assigned GPU must be available.
Import and construction are offline. There is no standalone inference path.
"""
import time

import paths11
import device
import dispatch10
import guard10
import live_gpu
from packets import LOAD, PILOT, setup
from preload_check import TraceWatch
from schedule11 import schedule
from guard10 import require


def validate(plan):
    slots = schedule()
    require(len(slots) == 144 and list(plan) == [LOAD, PILOT, *(s['key'] for s in slots)],
            'wrong study order or budget')
    require(all(plan[k] == v for k, v in setup().items()), 'changed setup')
    require(len(set(plan.values())) == 146, 'duplicate packet')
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


class _ParallelWatch(live_gpu._StudyWatch):
    """Use the ordinary inventory, without p02's peer idleness/baseline tests."""

    start = TraceWatch.start

    def sample(self):
        with self.guard:
            try:
                start = time.monotonic_ns()
                live = self.service
                runner = live.runner if self.phase != 'release' else None
                models = live._http('ps')['models'] if runner else []
                # Includes pre/post NVML ancestry scans, pin checks, foreign
                # compute on this GPU and our processes on ANY other GPU.
                row = TraceWatch.sample(self)
                gpu = row['devices'][self.uid]
                require(0 <= gpu['util'] <= 100 and gpu['mib'] >= 0, 'invalid device observation')
                if runner:
                    live_gpu._resident(models, gpu, runner, row['owners'], self.initial[self.uid]['mib'])
                sample = dict(row, start_ns=start, device_start_ns=self.inv.start, device_ns=self.inv.end,
                              at_ns=time.monotonic_ns(), wall_ns=time.time_ns(), loaded=bool(models),
                              ps=models, ps_checked=runner is not None, runner=runner,
                              util=gpu['util'], key=live.pending)
                line = guard10.encode(sample) + b'\n'
                require(self.monitor.write(line) == len(line), 'short monitor write')
                guard10.verify_gap(self.observed[-1] if self.observed else None, sample)
                self.observed.append(sample)
                return sample
            except BaseException as exc:
                self.error = self.error or str(exc) or type(exc).__name__
                self.service.cancel_post()
                raise


class Live(live_gpu.Live):
    def __init__(self, root, allowed, plan):
        require(root == paths11.RUN / 'live' and callable(allowed), 'wrong study session')
        validate(plan)
        self.packets = dict(plan)
        self.allowed, self.out = allowed, root / 'service'
        self.pending = self.window = self.response = self.active = self.runner = None
        self.sent, self.proofs = set(), {}
        self.posts = 0
        self.kind, self.action, self.cleanup = 'inference', 'study11', None
        self.inv = self.watch = self.proc = self.pidfd = self.owner = None
        self.details = dict(action=self.action, started_wall_ns=time.time_ns())
        self.res = dict(pid=None, returned=False, monitor_ok=False)
        self.open = False

    def _authorized(self):
        require(self.allowed() is True, 'study authorization ended')

    def _http(self, endpoint, body=None):
        if body is not None:
            require(self.open and self.pending in self.sent and self.posts < len(self.packets)
                    and self.posts + 1 == len(self.sent) and body == self.packets[self.pending],
                    'unreserved POST')
        return super()._http(endpoint, body)

    def watch_class(self, inv, uid, out):
        return _ParallelWatch(self, inv, uid, out)

    def _release_record(self):
        devices = self.details.get('final', {})
        watch = self.watch
        card = devices.get(self.uid)
        remaining = self.details.get('remaining')
        returned = bool(watch and self.res['returned'] and card
                        and card['index'] == watch.index and self.details.get('listener') is None
                        and remaining == [] and device.returned(card, watch.initial[self.uid], remaining)
                        and set(watch.known) == set(watch.bound) == watch.dead and not watch.draining)
        rows = watch.rows if watch else []
        peer_active = sum(any(d['compute'] for name, d in r['devices'].items() if name != self.uid)
                          for r in rows)
        return dict(returned=returned, monitor_ok=self.res['monitor_ok'] and
                    not self.details.get('shutdown_error'), pending=self.pending,
                    posts=self.posts, samples=len(rows), pilot_sha256=self.proofs.get(PILOT),
                    devices=devices, pids=sorted(watch.known) if watch else [],
                    remaining=remaining, listener=self.details.get('listener'),
                    monitor_error=watch.error if watch else None,
                    shutdown_error=self.details.get('shutdown_error'),
                    max_gap_ms=self.details.get('max_gap_ms'), max_util_pct=self.details.get('max_util_pct'),
                    peak_mib=self.res.get('peak_mib'), peer_compute_samples=peer_active,
                    wall_ns=time.time_ns(), clock=self.window)

    def close(self):
        self.open = False
        if self.watch:
            with self.watch.guard:
                self.watch.phase = self.watch.stage = 'release'
        try:
            self.finish()
        finally:
            try:
                if self.inv:
                    self.inv.close()
            finally:
                release = self._release_record()
                guard10._save(self.out / 'released.json', release)
        require(release['returned'] and release['monitor_ok'], 'incomplete GPU return or monitoring')
