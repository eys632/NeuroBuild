"""Validate per-request monitoring against the ledger and summarize local samples."""
from collections import Counter
from datetime import datetime, timezone, timedelta
import json
import math
from statistics import fmean, median

from compat09 import LAB
from linux09 import _read_json, _read, _directory
from session09 import ensure,record
from seal09 import FILE
from tables09 import table


def local(t):
    return datetime.fromtimestamp(t,timezone(timedelta(hours=9))).isoformat(timespec='milliseconds')


def stats(nums):
    if not nums:
        return {}
    x = sorted(nums)
    return dict(n=len(x),low=x[0],mean=fmean(x),median=median(x),
                p95=x[math.ceil(.95*len(x))-1],peak=x[-1])


def busy(a,b):
    total = b['total']-a['total']
    idle = b['idle']-a['idle']
    ensure(total>0 and 0<=idle<=total,'CPU tick order')
    return 100*(total-idle)/total


def phase(folder,name,baseline):
    uid = baseline['gpu']['uuid']
    start,end = [_read_json(folder/f'{name}-{s}.json') for s in ('start','end')]
    samples = [json.loads(line) for line in _read(folder/(name+'.jsonl')).splitlines()]
    ensure(samples and all(r['phase']==name for r in samples),'empty phase')
    series = [start,*samples,end]
    all_devices = set(start['devices'])
    ensure(uid in all_devices and len(all_devices)==2 and
           all(set(r['devices'])==all_devices for r in series),'inventory changed')
    peer, = all_devices-{uid}
    rows = []
    for prev,s in zip(series,series[1:]):
        a,b = s['devices'][uid],s['devices'][peer]
        elapsed = s['at']-prev['at']
        # Short launch transitions may read the same CPU tick.
        use = (busy(prev['cpu'],s['cpu']) if s['cpu']['total']>prev['cpu']['total'] else None)
        rows.append(dict(phase=name,kst=local(s['at']),elapsed_s=elapsed,cpu_pct=use,
                         load=s['cpu']['load'][0],gpu_util=a['util'],gpu_mib=a['mib'],
                         other_util=b['util'],other_mib=b['mib'],
                         runner_mib=max([m for pid,m in s['owned'] if pid==baseline['runner']],default=None)))
    if name=='collect':
        ensure(all(s['owned'] and all(p==baseline['runner'] and n>0 for p,n in s['owned'])
                   for s in samples),'runner identity gap')
    summary = dict(start=local(start['at']),end=local(end['at']),seconds=end['at']-start['at'],
                   cpu_pct=busy(start['cpu'],end['cpu']),
                   driver_cpu_s=end['cpu']['parent']-start['cpu']['parent'],
                   reaped_children_cpu_s=end['cpu']['children']-start['cpu']['children'],
                   intervals=stats([s['elapsed_s'] for s in rows]),
                   load1=stats([s['load'] for s in rows[:-1]]),
                   interval_cpu=stats([s['cpu_pct'] for s in rows if s['elapsed_s']>=1 and s['cpu_pct'] is not None]),
                   gpu_pct=stats([s['gpu_util'] for s in rows[:-1]]),
                   vram_mib=stats([r['devices'][uid]['mib'] for r in series]),
                   other_mib=stats([r['devices'][peer]['mib'] for r in series]),
                   other_pct=stats([r['devices'][peer]['util'] for r in series]),
                   inference_mib=stats([r['runner_mib'] for r in rows if r['runner_mib']]))
    return summary,rows


def report():
    seal = _read_json(FILE)
    root = LAB/'runs'/seal['id']
    dest = _directory(LAB/'review')
    attempts = {}
    series = []
    observed = []
    baseline = None
    for path in sorted((LAB/'ops').glob('*/execution.json'),key=lambda p:_read_json(p)['start']):
        folder = path.parent
        if (folder/'baseline.json').is_file():
            baseline = _read_json(folder/'baseline.json')
            ensure(baseline['ps']['digest']==seal['environment']['identity']['digest']
                   and baseline['ps']['context_length']==16384
                   and baseline['gpu']['uuid']==seal['environment']['hardware']['uuid']
                   and baseline['serve']!=baseline['runner'],'incorrect model')
        ensure(baseline is not None,'missing live proof')
        for name in ('pilot','collect','primary','replay'):
            if (folder/(name+'-end.json')).exists():
                result,rows = phase(folder,name,baseline)
                attempts.setdefault(name,[]).append(result)
                series.extend(rows)
    checks = Counter()
    slots = _read_json(root/'collector/checkpoint.json')['data']['slots']
    sent = Counter(x['request'] for x in slots if x['state']=='received')
    for path in (root/'sessions').glob('*/*.json'):
        entry = _read_json(path)
        if 'samples' not in entry:
            continue
        checks[entry['request']]+=1
        for s in entry['samples']:
            ensure(s['gpu']['uuid']==baseline['gpu']['uuid'] and s['runner_mib']>0,'sample mismatch')
            observed.append(s)
    ensure(checks==sent,'request coverage')
    calls = _read_json(root/'primary/usage.json')['requests']
    latency = {arm:stats([r['seconds'] for k,r in calls.items()
                   if k.split('-')[-1].startswith(arm) and r['seconds'] is not None]) for arm in 'ABCD'}
    ram = []
    if (LAB/'ops/memory.jsonl').is_file():
        for line in _read(LAB/'ops/memory.jsonl').splitlines():
            obj = json.loads(line)
            mem = obj['ram_kib']
            ram.append(dict(at=local(obj['at']),used_gib=(mem['MemTotal']-mem['MemAvailable'])/2**20,
                            available_gib=mem['MemAvailable']/2**20,
                            swap_used_gib=(mem['SwapTotal']-mem['SwapFree'])/2**20))
        table(dest/'ram.csv',ram)
    table(dest/'resources.csv',series)
    usage = dict(phases=attempts,observed_requests=sum(checks.values()),observations=len(observed),
                 api_latency_including_guard_s=latency,
                 monitoring_pct=stats([s['gpu']['util'] for s in observed]),
                 runner_mib=stats([s['runner_mib'] for s in observed]),
                 ram_used_gib=stats([s['used_gib'] for s in ram]))
    record(dest/'resources.json',usage)
    print('request coverage',sum(checks.values()),'samples',len(observed))


if __name__=='__main__':
    report()
