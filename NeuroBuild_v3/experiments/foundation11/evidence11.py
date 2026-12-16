"""Offline evidence cross-checks and private CSVs. No service or model calls."""
import csv
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
from pathlib import Path
import re
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths11 import RUN
from ledger11 import LIVE, read_complete, save
from run11 import FROZEN, read_seal
from stage10 import sha, source, encode, require, exclusive

ZONE = timezone(timedelta(hours=9))
SERVICE = LIVE/'service'


def kst(ns):
    return datetime.fromtimestamp(ns / 1e9, ZONE).isoformat(timespec='milliseconds')


def check_numbers(rows, truth):
    """Recount using endpoints only, including each paired intent and all restorations."""
    pins = {}
    for row in rows:
        states = truth[str(row['family'])][row['intent']]
        seen, passed = {}, []
        require(states.keys() == row['states'].keys() and len(states) == 13, '13 states')
        for name, expected in states.items():
            v = row['states'][name]
            ends = (v['lo'], v['hi'])
            match = v['lo'] is not None and all(abs(expected[k]-v[k]) <= 1e-9 for k in ('lo', 'hi'))
            if v['lo'] is not None:
                require(v['size'] > 0 and v['hi'] == v['lo']+v['size'], 'size binding')
                if row['arm'] in 'BD':
                    expected_start = v['base']+v['offset']-dict(min=0, center=.5, max=1)[v['align']]*v['size']
                    require(abs(v['lo']-expected_start) <= 1e-9, 'place arithmetic')
            require(match == v['ok'], 'state verdict')
            token = tuple(sorted(expected['inputs'].items()))
            require(seen.setdefault(token, ends) == ends, 'restoration drift')
            passed.append(match)
        require(len(seen) == 8 and row['final'] == all(passed) and row['initial'] == passed[0],
                'assignment verdict')
        pins[row['family'], row['seed'], row['intent'], row['arm']] = all(passed)
    require(len(pins) == 144, 'one row per assignment')
    return {a: [sum(all(pins[f, s, i, a] for i in 'ab') for s in (101, 202, 303))
                for f in range(1, 7)] for a in 'ABCD'}


def service(plan, records):
    def read(name):
        return json.loads(source(SERVICE/name))

    start, returned = (json.loads(source(LIVE/k))['host'] for k in ('begin.json', 'returned.json'))
    model, release = read('resident.json'), read('released.json')
    env = json.loads(source(FROZEN/'freeze.json'))['environment']
    uid = env['gpu_uuid']
    pid = model['runner']['pid']
    require(model['runner']['parent'] == model['child']['pid'] and model['backend'] == 'CUDA'
            and model['context'] == 16384 and model['layers'] == 65 and model['version'] == env['service']
            and all(model[k] == env[k] for k in ('digest', 'model', 'quantization')), 'model')
    require(release['remaining'] == [] and release['listener'] is None and release['pending'] is None
            and release['returned'] and release['monitor_ok'] and returned['port_free']
            and not returned['card']['compute'] and returned['card']['mib'] <= start['card']['mib'],
            'not returned')
    log = source(SERVICE/'child.log').decode(errors='replace')
    require(len(re.findall(r'POST\s+"/api/chat"', log)) == log.count('POST ') == len(plan) == 146,
            'service POST count')
    clocks = []
    for n, key in enumerate(plan, 1):
        row = read(key+'-after.json')
        sample = row['sample']
        gpu = sample['devices'][uid]
        ps, = sample['ps']
        require(row['uid'] == uid and row['posts'] == n and sample['runner'] == model['runner']
                and ps['digest'] == model['digest'] and ps['context_length'] == 16384
                and ps['details']['quantization_level'] == 'Q4_K_M'
                and set(gpu['compute']) == {str(pid)} and gpu['compute'][str(pid)] > 0,
                'post receipt residency')
        clock = row['clock']
        require(not clocks or clock['start'] > clocks[-1]['end'], 'overlapping POST')
        clocks.append(clock)
    load, pilot = list(plan)[:2]
    require(records[load]['stage'] == 'load' and records[pilot]['stage'] == 'ok', 'setup')
    observed, active, peers = 0, 0, 0
    peak, util = 0, 0
    for line in source(SERVICE/'monitor.jsonl').splitlines():
        item = json.loads(line)
        observed += 1
        card = item['devices'][uid]
        owners = {str(p['pid']) for p in item['owners']}
        require(card['index'] == start['card']['index'], 'device index')
        other = {p for name, d in item['devices'].items() if name != uid for p in d['compute']}
        require(not other.intersection(owners), 'cross-use')
        peers += bool(other)
        peak = max(peak, card['mib'])
        util = max(util, card['util'])
        active += item['loaded'] and item['util'] > 0
    require(peak == release['peak_mib'] and util == release['max_util_pct']
            and peers == release['peer_compute_samples'] and active > 0, 'monitor recount')
    return dict(start=kst(start['wall_ns']), released=kst(release['wall_ns']), checked=kst(returned['wall_ns']),
                seconds=(release['wall_ns']-start['wall_ns'])/1e9,
                pre_mib=start['card']['mib'], post_mib=returned['card']['mib'],
                loaded_mib=read(load+'-after.json')['sample']['devices'][uid]['mib'], peak_mib=peak,
                util=util, samples=observed, peer_active_samples=peers, loaded_positive=active,
                max_gap_ms=release['max_gap_ms'], pilot_positive=read(pilot+'-after.json')['proof']['positive'],
                pilot_usage={k: records[pilot][k] for k in ('tokens_in', 'tokens_out', 'latency_ms')},
                load_ms=records[load]['latency_ms'], posts=len(plan), generated=len(plan)-1,
                trial_seconds=(clocks[-1]['end']-clocks[2]['start'])/1e9)


def publish(name, data):
    path = RUN/name
    if not path.exists():
        save(path, data)
    require(source(path) == data, 'changed local export')


def csv_bytes(rows):
    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode('utf-8-sig')


def export(rows, truth):
    judgments, edits = [], []
    for r in rows:
        data = {k: v for k, v in r.items() if k not in ('expression', 'states', 'choices', 'fixed_states')}
        for k in ('expression', 'choices', 'fixed_states'):
            data[k] = json.dumps(r[k], ensure_ascii=False)
        judgments.append(data)
        for name, item in r['states'].items():
            expected = truth[str(r['family'])][r['intent']][name]
            edits.append(dict(key=r['key'], state=name, inputs=json.dumps(expected['inputs']),
                              expected_lo=expected['lo'], expected_hi=expected['hi'], **item))
    publish('requests.csv', csv_bytes(judgments))
    publish('states.csv', csv_bytes(edits))


def main():
    with exclusive(RUN):
        seal, plan, truth = read_seal()
        raw = source(RUN/'primary.json')
        require(raw == source(RUN/'replay.json'), 'replay mismatch')
        data = json.loads(raw)
        require(data['seal'] == seal, 'result seal')
        records = read_complete(LIVE, seal, plan)
        for row in data['rows']:
            receipt = records[row['key']]
            for k in ('request_sha', 'response_sha', 'tokens_in', 'tokens_out', 'latency_ms'):
                require(receipt.get(k) == row[k], 'receipt field')
        recount = check_numbers(data['rows'], truth)
        require(all(v == data['summary']['arms'][k]['by_family'] for k, v in recount.items()), 'recount')
        audit = dict(sha256=sha(raw), by_family=recount, **service(plan, records))
        export(data['rows'], truth)
        publish('audit.json', encode(audit))
        print(json.dumps(audit, indent=2))


if __name__ == '__main__':
    main()
