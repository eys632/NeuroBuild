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

from paths12 import RUN
from ledger12 import LIVE, read_complete, save
from run12 import FROZEN, read_seal
from stage10 import sha, source, encode, require, exclusive

ZONE = timezone(timedelta(hours=9))
SERVICE = LIVE/'service'


def kst(ns):
    return datetime.fromtimestamp(ns / 1e9, ZONE).isoformat(timespec='milliseconds')


def check_numbers(rows, truth):
    """Independent reconstruction of every verdict and count from saved numbers."""
    from truth12 import PRIMARY, MOVED
    from input12 import lengths
    totals = {k: {a: [0, 0] for a in 'ABC'} for k in ('primary', 'moved')}
    by_id = {}
    for row in rows:
        f, i, a, s = (row[k] for k in ('family', 'intent', 'arm', 'seed'))
        refs = truth[str(f)][i]
        require(tuple(row['states']) == tuple(refs) == PRIMARY+MOVED, 'labels')
        seen, ok = {}, {}
        for name, target in refs.items():
            item = row['states'][name]
            pos = target['inputs']
            ends = item['lo'], item['hi']
            token = tuple(sorted(pos.items()))
            require(seen.setdefault(token, ends) == ends, 'restoration')
            check = totals['primary' if name in PRIMARY else 'moved'][a]
            check[0] += 1
            if ends[0] is not None:
                check[1] += 1
                if a == 'C':
                    start = pos['S']
                    end = start + pos[lengths[f]]
                    anchors = {'frame.min': start, 'frame.max': end, 'frame.center': (start+end)/2,
                               'world.zero': 0}
                    require(abs(anchors[row['expression']['base']]-item['base']) <= 1e-9, 'anchor')
                target_point = item['base'] + item['offset']
                measured = dict(min=ends[0], max=ends[1], center=sum(ends)/2)[item['align']]
                require(abs(measured-target_point) <= 1e-9 and item['size'] > 0
                        and ends[1] == ends[0]+item['size'], 'placement')
            else:
                require(ends[1] is None, 'half interval')
            ok[name] = ends[0] is not None and all(abs(item[d]-target[d]) <= 1e-9 for d in ('lo','hi'))
            require(ok[name] == item['ok'], 'endpoint mismatch')
        flags = dict(initial=ok['start'], final=all(ok[n] for n in PRIMARY), moved=all(ok[n] for n in MOVED),
                     all17=all(ok.values()))
        require(len(seen) == 12 and all(row[k] == v for k, v in flags.items()), 'verdict changed')
        by_id[a, f, i, s] = flags
    require(len(by_id) == 108, 'missing submission')
    by_family = {a: {label: [sum(all(by_id[a, f, i, s][field] for i in 'ab')
                            for s in (101, 202, 303)) for f in range(1,7)]
                     for field, label in [('initial','by_family_initial'), ('final','by_family'),
                                         ('moved','by_family4'), ('all17','by_family17')]}
                 for a in 'ABC'}
    return totals, by_family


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
    require(len(re.findall(r'POST\s+"/api/chat"', log)) == log.count('POST ') == len(plan) == 110,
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
    from grade12 import PRIMARY
    for r in rows:
        data = {k: v for k, v in r.items() if k not in ('expression', 'states', 'delta', 'motion', 'dx', 'uses_s')}
        for k in ('expression', 'motion', 'dx', 'uses_s'):
            data[k] = json.dumps(r[k], ensure_ascii=False)
        judgments.append(data)
        for name, item in r['states'].items():
            expected = truth[str(r['family'])][r['intent']][name]
            edits.append(dict(key=r['key'], lane='primary' if name in PRIMARY else 'moved', state=name, inputs=json.dumps(expected['inputs']),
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
        totals, recount = check_numbers(data['rows'], truth)
        require(all(v == data['summary']['arms'][a][k] for a, values in recount.items()
                    for k,v in values.items()), 'recount')
        evidence = []
        cached = dict.fromkeys('ABC', 0)
        public = json.loads(source(FROZEN/'public.json'))
        for j, row in enumerate(data['rows']):
            reply = json.loads(source(LIVE/f'journal/main/{j:03d}.response'))
            cached[row['arm']] += reply.get('prompt_eval_cached_count', 0)
            label = str(row['family'])+row['intent']
            assigned = truth[str(row['family'])][row['intent']]
            for k in ('start','x'):
                v = row['states'][k]
                evidence.append(dict(key=row['key'], quote=public[label]['quote'],
                    raw_json_string=json.dumps(reply['message']['content'], ensure_ascii=False),
                    state=k, inputs=json.dumps(assigned[k]['inputs']), expected_lo=assigned[k]['lo'],
                    expected_hi=assigned[k]['hi'], base=v['base'], lo=v['lo'], hi=v['hi'],
                    align=v['align'], offset=v['offset'], size=v['size'], ok=v['ok'], reason=v['reason']))
        publish('submissions.csv', csv_bytes(evidence))
        audit = dict(sha256=sha(raw), states=totals, by_family=recount, cache_field=cached,
                     **service(plan, records))
        export(data['rows'], truth)
        publish('audit.json', encode(audit))
        print(json.dumps(audit, indent=2))


if __name__ == '__main__':
    main()
