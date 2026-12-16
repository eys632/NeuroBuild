"""Audit the interrupted study 13 prefix from saved evidence only. No host or device probes."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths13 import RUN
import ledger13
from ledger13 import LIVE, LOAD, PILOT, POSTS, save
from run13 import FROZEN, read_seal
from stage10 import encode, exclusive, require, sha, source
from guard10 import evidence, verify_gap
from jobs import backend

ZONE = timezone(timedelta(hours=9))
SERVICE = LIVE/'service'
# This is the observed interruption boundary, never an extra allocation or a resume point.
CONFIRMED = 97


def read_prefix(seal, plan):
    """Return the two setup records and 95 confirmed trials, without changing the journal."""
    require(len(plan) == POSTS == 290 and list(plan)[:2] == [LOAD, PILOT], 'plan')
    require(not any(p.name in ('proofs.json', 'returned.json') for p in LIVE.iterdir()),
            'unexpected completion record')
    with ledger13.books(LIVE, seal, plan, mock=False) as (pilot, main):
        rows = {**pilot.rows, **main.rows}
        require(list(rows) == list(plan) and pilot.pending is None and main.pending is None,
                'unexpected pending reservation')
        confirmed, proofs = {}, {}
        for n, (key, row) in enumerate(rows.items(), 1):
            require(not row['hold'] and row['request_sha'] == sha(plan[key]), 'hold or changed request')
            if n > CONFIRMED:
                require(row['state'] == row['stage'] == 'unreached'
                        and 'receipt_sha' not in row and 'response_sha' not in row, 'spent suffix')
                continue
            require(row['state'] == 'confirmed' and row['status'] == 200
                    and row['stage'] in (('load',) if key == LOAD else ('ok', 'truncated'))
                    and row['latency_ms'] >= 0, 'unconfirmed prefix')
            digest = sha(source(SERVICE/(key+'-after.json')))
            proofs[key] = ledger13._receipt(LIVE, row, digest, False, n)
            confirmed[key] = row
        require({p.name for p in SERVICE.iterdir() if p.name.endswith(('-before.json', '-after.json'))}
                == {f'{key}-{phase}.json' for key in confirmed for phase in ('before', 'after')},
                'unexpected or missing call evidence')
        require(source(LIVE/'gate.json') == ledger13._gate(seal, proofs), 'changed setup gate')
        release = _read('released.json')
        require(release['pilot_sha256'] == proofs[PILOT]['evidence'] and not release.get('mock')
                and release['posts'] == len(confirmed) == CONFIRMED
                and release['pending'] == list(plan)[CONFIRMED] and release['clock'] is None,
                'wrong service boundary')
    return confirmed


def kst(ns):
    return datetime.fromtimestamp(ns / 1e9, ZONE).isoformat(timespec='milliseconds')


def _read(name):
    return json.loads(source(SERVICE/name))


def _lines(name):
    raw = source(SERVICE/name)
    require(raw.endswith(b'\n'), 'truncated observations')
    return [json.loads(line) for line in raw.splitlines()]


def _resident(sample, model, uid):
    runner = model['runner']
    card = sample['devices'][uid]
    pid = str(runner['pid'])
    ps, = sample['ps']
    require(sample['loaded'] and sample['ps_checked'] and sample['runner'] == runner
            and runner in sample['owners'] and set(card['compute']) == {pid} and card['compute'][pid] > 0
            and ps['name'] == model['model'] and ps['digest'] == model['digest']
            and ps['context_length'] == 16384 and ps['size_vram'] > 0
            and ps['details']['quantization_level'] == model['quantization'], 'resident model or child')


def _monitor(model, uid, release, pilot, checkpoints):
    samples = _lines('monitor.jsonl')
    traces = _lines('timeline.jsonl')
    pins = {e['identity']['pid']: e['identity'] for e in traces if e['event'] == 'pin'}
    exited = {e['pid'] for e in traces if e['event'] == 'exit_confirmed'}
    require(set(release['pids']) == set(pins) == exited and traces[-1]['event'] == 'closed'
            and traces[-1]['pinned'] == traces[-1]['exited'] == len(pins)
            and all(pins[model[k]['pid']] == model[k] for k in ('child', 'runner')), 'process history')
    require(len(samples) == release['samples'] > 1 and samples[-1]['key'] == release['pending'],
            'sample count or last pending key')
    events = [e for e in traces if e['event'] == 'sample']
    failures = [e for e in traces if e['event'] == 'sample_failure']
    require([e['stage'] for e in failures] == ['generation', 'generation', 'release']
            and all(e['reason'] == release['monitor_error'] for e in failures)
            and samples[-1]['at_ns'] < failures[0]['mono_ns'] < failures[-1]['mono_ns'] < traces[-1]['mono_ns']
            and failures[0]['wall_ns'] <= failures[-1]['wall_ns'] <= release['wall_ns'],
            'interruption timeline')
    peaks, utilization, peers, active, gap = 0, 0, 0, 0, 0
    previous = None
    for item, raw, event in zip(samples, _lines('observations.jsonl'), events, strict=True):
        verify_gap(previous, item)
        require(event['at_ns'] == raw['mono_ns'] and event['start_ns'] == raw['start_ns']
                and item['device_start_ns'] == event['device_start_ns']
                and item['device_ns'] == event['device_ns']
                and all(event[k] == item['devices'][uid][k] for k in ('mib', 'util', 'compute')),
                'timeline sample')
        if previous is not None:
            gap = max(gap, item['mono_ns'] - previous['mono_ns'])
        previous = item
        require(not raw.get('failure') and all(item[k] == raw[k] for k in
                ('mono_ns', 'phase', 'devices', 'owners', 'retiring')), 'observation mismatch')
        card = item['devices'][uid]
        known = item['owners'] + item['retiring']
        require(all(pins[p['pid']] == p for p in known)
                and set(card['compute']) <= {str(p['pid']) for p in known}
                and card['index'] == model['initial'][uid]['index']
                and card['util'] == item['util'], 'device or ownership mismatch')
        other = {p for name, d in item['devices'].items() if name != uid for p in d['compute']}
        require(not other.intersection(map(str, pins)), 'cross-use')
        peers += bool(other)
        peaks = max(peaks, card['mib'])
        utilization = max(utilization, card['util'])
        if item['loaded']:
            _resident(item, model, uid)
            active += item['util'] > 0
        if item['at_ns'] in checkpoints:
            require(item == checkpoints.pop(item['at_ns']), 'different call observation')
    require(not checkpoints and peaks == release['peak_mib'] and utilization == release['max_util_pct']
            and peers == release['peer_compute_samples'] and active > 0
            and gap / 1e6 == release['max_gap_ms'], 'monitor recount')
    clock, proof = pilot['clock'], pilot['proof']
    require(evidence(samples[:proof['samples']], clock['start'], clock['sent'], clock['headers'],
                     clock['end'], model['runner']) == proof, 'pilot witness')
    return dict(peak_mib=peaks, util=utilization, samples=len(samples), peer_active_samples=peers,
                loaded_positive=active, max_gap_ms=gap / 1e6, pilot_positive=proof['positive'],
                pinned_exited=len(pins), last_sample=kst(samples[-1]['wall_ns']),
                first_failure=kst(failures[0]['wall_ns']), first_failure_wall_ns=failures[0]['wall_ns'],
                failed_samples=len(failures), failure_stages=[e['stage'] for e in failures],
                observed_cross_use=False)


def service(plan, records):
    start = json.loads(source(LIVE/'begin.json'))['host']
    interruption = json.loads(source(LIVE/'interrupted.json'))
    independent = json.loads(source(RUN/'checks/return-independent.log'))
    model, release = _read('resident.json'), _read('released.json')
    env = json.loads(source(FROZEN/'freeze.json'))['environment']
    uid = env['gpu_uuid']
    require(model['child'] == _read('child.json') and model['runner']['parent'] == model['child']['pid']
            and model['backend'] == 'CUDA' and model['context'] == 16384 and model['layers'] == 65
            and model['version'] == env['service'] and model['quantization'] == 'Q4_K_M'
            and all(model[k] == env[k] for k in ('digest', 'model', 'quantization')), 'model')
    require(start['port_free'] and not start['card']['compute']
            and start['card']['index'] == model['initial'][uid]['index'], 'preflight')
    require(interruption['kind'] == 'Stop' and not interruption['signals']
            and interruption['reason'] == release['monitor_error'] == 'device_query_error'
            and release['returned'] is False and release['monitor_ok'] is False
            and release['devices'] == {} and release['remaining'] is None and release['shutdown_error'] is None
            and release['wall_ns'] <= interruption['wall_ns'] <= independent['time_ns'], 'stop evidence')
    # An independent port / lock / process check cannot certify device memory return.
    require(independent['port_free'] is True and independent['old_pids_present'] == []
            and independent['reacquired'] is True and independent['released_lock'] is True
            and 'nvmlDeviceGetHandleByUUID' in independent['query_error']
            and 'Unknown Error' in independent['query_error'], 'independent check')
    trace = source(RUN/'checks/live.log').decode()
    progress = re.findall(r'^(\d+) (\S+) (\d+) /290 confirmed$', trace, re.MULTILINE)
    require([(key, int(n)) for _, key, n in progress] == [(k, n) for n, k in enumerate(records, 1)],
            'collector progress')
    require(trace.count('nvmlDeviceGetMemoryInfo_v2') == 2
            and trace.count('device.Stop: device_query_error') == 2
            and ' in _one' in trace and ' in _check' in trace and ' in finish' in trace,
            'pre-reservation or cleanup traceback')
    log = source(SERVICE/'child.log').decode(errors='replace')
    backend(log, uid, True)
    require(len(re.findall(r'POST\s+"/api/chat"', log)) == len(re.findall(r'\bPOST\s+', log))
            == release['posts'] == len(records) == CONFIRMED, 'service POST count')
    require(list(records) == list(plan)[:CONFIRMED] and list(plan)[:2] == [LOAD, PILOT]
            and records[LOAD]['stage'] == 'load' and records[PILOT]['stage'] == 'ok', 'setup')
    clocks, checkpoints, bindings = [], {}, {}
    for n, key in enumerate(records, 1):
        before = _read(key+'-before.json')
        prior = before['sample']
        require(before['posts'] == n-1 and prior['key'] == key, 'pre-call evidence')
        if key == LOAD:
            require(not prior['loaded'] and not prior['devices'][uid]['compute'], 'preload')
        else:
            _resident(prior, model, uid)
        row = _read(key+'-after.json')
        sample = row['sample']
        require(row['uid'] == uid and row['posts'] == n and sample['key'] == key
                and row['request_sha256'] == records[key]['request_sha'] == sha(plan[key])
                and row['response_sha256'] == records[key]['response_sha'], 'post receipt')
        _resident(sample, model, uid)
        clock = row['clock']
        require(prior['at_ns'] <= clock['start'] <= clock['sent'] < clock['headers'] <= clock['end']
                <= sample['start_ns'] and (not clocks or prior['start_ns'] > clocks[-1]['end'])
                and sample['wall_ns'] <= int(progress[n-1][0]), 'POST timing')
        clocks.append(clock)
        checkpoints[prior['at_ns']] = prior
        checkpoints[sample['at_ns']] = sample
        bindings[key] = [records[key]['receipt_sha'], sha(source(SERVICE/(key+'-after.json')))]
    require(len(checkpoints) == 2*CONFIRMED, 'duplicate sample')
    monitor = _monitor(model, uid, release, _read(PILOT+'-after.json'), checkpoints)
    require(int(progress[-1][0]) <= monitor['first_failure_wall_ns'], 'failure before confirmation')
    trials = list(records.values())[2:]
    usage = {}
    for name in ('tokens_in', 'tokens_out', 'latency_ms'):
        values = [row.get(name) for row in trials]
        usage[name] = sum(values) if None not in values else None
    return dict(start=kst(start['wall_ns']), stop_record=kst(interruption['wall_ns']),
                checked=kst(independent['time_ns']), start_wall_ns=start['wall_ns'],
                stop_wall_ns=interruption['wall_ns'], checked_wall_ns=independent['time_ns'],
                seconds=(interruption['wall_ns']-start['wall_ns'])/1e9, pre_mib=start['card']['mib'],
                post_mib=None, loaded_mib=_read(LOAD+'-after.json')['sample']['devices'][uid]['mib'],
                pilot_usage={k: records[PILOT].get(k) for k in ('tokens_in', 'tokens_out', 'latency_ms')},
                load_ms=records[LOAD]['latency_ms'], posts=len(records), generated=len(records)-1,
                preloads=1, pilots=1, trials=len(trials), trial_usage=usage,
                trial_ms=usage['latency_ms'], trial_seconds=(clocks[-1]['end']-clocks[2]['start'])/1e9,
                prefix_bindings_sha256=sha(encode(bindings)), complete=False, unreserved=len(plan)-len(records),
                pending_trial=len(trials)+1, pending_reserved=False, pending_sent=False,
                monitor_error=release['monitor_error'], failed_query='nvmlDeviceGetMemoryInfo_v2',
                returned=release['returned'], monitor_ok=release['monitor_ok'],
                independent=dict(port_free=True, old_pids_present=False, lock_reacquired_and_freed=True,
                                 failed_query='nvmlDeviceGetHandleByUUID', device_return_verified=False),
                **monitor)


def verified(seal, plan, rows=None):
    require(json.loads(source(LIVE/'begin.json'))['seal'] == seal, 'begin seal')
    records = read_prefix(seal, plan)
    if rows is not None:
        require([r['key'] for r in rows] == list(records)[2:], 'trial order')
        for row in rows:
            record = records[row['key']]
            require(record['stage'] == row['envelope'] and record['text'] == row['raw']
                    and all(row[k] == record.get(k) for k in
                            ('request_sha', 'response_sha', 'tokens_in', 'tokens_out', 'latency_ms'))
                    and all(len(row[k]['states']) == 17 for k in ('official', 'quoted')), 'result mismatch')
    return encode(dict(seal=seal, **service(plan, records)))


def main():
    os.umask(0o077)
    with exclusive(RUN):
        seal, plan, _ = read_seal()
        raw = verified(seal, plan)
        target = RUN/'service-audit.json'
        if not target.exists():
            save(target, raw)
        require(source(target) == raw, 'changed service audit')
        print(json.dumps(json.loads(raw), indent=2))


if __name__ == '__main__':
    main()
