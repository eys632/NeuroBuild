"""Offline by default. An explicit, separate suffix approval is required before start."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import signal
import sys
import time

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))

from paths_r import LAB, RUN, LIVE, ORIGINAL
from freeze_r import prepare, read_seal, guard_namespace
from plan_r import LIMITS, CUMULATIVE, POSTS
from ledger_r import books, read_complete, directory, send, save
from stage10 import require, encode, exclusive, source, sha
import local


def inspect():
    seal,plan = read_seal()
    result = dict(run=RUN.name,seal=seal,budget=LIMITS,cumulative_limit=CUMULATIVE,
                  first=list(plan)[2],last=list(plan)[-1],attempted=LIVE.exists(),
                  closed_posts=97,closed_generations=96,closed_trials=95)
    if LIVE.exists():
        with books(LIVE,seal,plan,mock=False) as pair:
            result['journal']=[dict(Counter(r['state'] for r in book.rows.values())) for book in pair]
        result['interrupted']=(LIVE/'interrupted.json').exists()
        result['verified_return']=(LIVE/'returned.json').exists()
    else:
        result.update(reservations=0,unattempted_trials=193)
    return result


def verify_return(begin, end, receipt, seal):
    from device import returned
    first,final = begin['host'],receipt['host']
    uid = first['uid']
    require(begin['seal']==seal==receipt['seal'] and first['samples']==3 and final['samples']==1
            and receipt['lock_reacquired_and_freed'] and first['port_free'] and final['port_free']
            and not first['card']['compute'] and final['uid']==uid
            and first['card']['index']==final['card']['index']==end['devices'][uid]['index']
            and first['wall_ns']<=end['wall_ns']<=final['wall_ns']
            and end['returned'] and end['monitor_ok'] and end['port_free']
            and end['service_exited'] and end['pins_exited'] and end['remaining']==[]
            and returned(final['card'],first['card'],end['remaining'])
            and returned(end['devices'][uid],first['card'],end['remaining']),
            'post-run baseline or service release not confirmed')


def completed():
    seal, plan = read_seal()
    records = read_complete(LIVE,seal,plan)
    begin, end, receipt = [json.loads(source(LIVE/k)) for k in
                           ('begin.json','service/released.json','returned.json')]
    verify_return(begin,end,receipt,seal)
    require(receipt['release_sha']==sha(source(LIVE/'service/released.json'))
            and not (LIVE/'postflight/nvml-failure.json').exists(), 'release changed')
    return seal,{k:records[k] for k in list(plan)[2:]}


def _execute(args):
    require(args.execute and args.approve_193 and args.approve_preload and args.approve_pilot
            and args.host_clear and args.seal, 'explicit approval, operational clearance and seal required')
    seal, plan = read_seal(start=True)
    require(seal==args.seal,'incorrect seal')
    from host_r import probe
    from live_r import Live
    cancelled = []
    for sig in (signal.SIGINT,signal.SIGHUP,signal.SIGTERM):
        signal.signal(sig,lambda n,_:cancelled.append(n))

    def report(key,n):
        print(time.time_ns(),key,n,'/',POSTS,'confirmed',flush=True)

    # A failed probe has no collector, journal, service or POST. No retry loop.
    with local.gpu_lock():
        require(local.listener() is None, 'occupied listener')
        checks = directory(RUN/'prechecks',create=not (RUN/'prechecks').exists())
        out = checks/str(time.time_ns())
        try:
            host = probe(out,'preflight')
        except BaseException as exc:
            if out.is_dir():
                save(out/'blocked.json',encode(dict(wall_ns=time.time_ns(),error=type(exc).__name__)))
            raise
        guard_namespace()
        expected = json.loads(source(ORIGINAL/'frozen/freeze.json'))['environment']
        require(host['uid']==expected['gpu_uuid'], 'wrong preflight UUID')
        require(not cancelled and not LIVE.exists(), 'cancelled or duplicate')
        directory(LIVE,True)
        save(LIVE/'begin.json', encode(dict(seal=seal,host=host,probe=out.name)))
        try:
            with books(LIVE,seal,plan,mock=False,create=True):
                pass
            session = Live(LIVE,lambda:not cancelled,plan)
            session.approved_host = host
            with session as gpu:
                require(gpu.uid==host['uid'] and gpu.watch.index==host['card']['index'], 'device changed')
                send(LIVE,seal,plan,gpu,mock=False,progress=report)
        except BaseException as exc:
            save(LIVE/'interrupted.json',encode(dict(wall_ns=time.time_ns(),reason=str(exc)[:500],
                                                     kind=type(exc).__name__,signals=cancelled)))
            raise
    try:
        with local.gpu_lock():
            post = probe(LIVE/'postflight','postflight')
        raw = source(LIVE/'service/released.json')
        receipt = dict(seal=seal,host=post,lock_reacquired_and_freed=True,release_sha=sha(raw))
        verify_return(json.loads(source(LIVE/'begin.json')),json.loads(raw),receipt,seal)
        read_complete(LIVE,seal,plan)
        save(LIVE/'returned.json',encode(receipt))
    except BaseException as exc:
        save(LIVE/'interrupted.json',encode(dict(wall_ns=time.time_ns(),reason=str(exc)[:500],
                                                 kind=type(exc).__name__,phase='return')))
        raise
    return inspect()


def stopped_resources():
    """After releasing our lock, check process presence only. No further GPU calls."""
    facts = dict(wall_ns=time.time_ns(), device_return_verified=False,
                 port_free=None, lock_reacquired_and_freed=False, remaining_pids=None)
    try:
        with local.gpu_lock():
            facts['port_free'] = local.listener() is None
        facts['lock_reacquired_and_freed'] = True
    except Exception as exc:
        facts['host_error'] = type(exc).__name__
    try:
        end = json.loads(source(LIVE/'service/released.json'))
        facts['remaining_pids'] = [pid for pid in end['pids']
                                   if type(pid) is int and pid>1 and Path('/proc',str(pid)).exists()]
        facts['pins_exited'] = end['pins_exited']
        facts['service_exited'] = end['service_exited']
    except Exception as exc:
        facts['release_error'] = type(exc).__name__
    save(LIVE/'after-stop.json',encode(facts))


def execute(args):
    require(not LIVE.exists() and not LIVE.is_symlink(), 'existing recovery attempt')
    try:
        return _execute(args)
    except BaseException as fatal:
        if LIVE.is_dir() and (LIVE/'interrupted.json').is_file():
            try:
                stopped_resources()
            except Exception as secondary:
                raise fatal from secondary
        raise


def main():
    os.umask(0o077)
    ap=argparse.ArgumentParser()
    ap.add_argument('action',choices=('prepare','inspect','start'))
    ap.add_argument('--seal')
    for flag in ('execute','approve-193','approve-preload','approve-pilot','host-clear'):
        ap.add_argument('--'+flag,action='store_true')
    args=ap.parse_args()
    if args.action!='start':
        require(not any(v for k,v in vars(args).items() if k!='action'), 'unexpected execution options')
    local.safe(LAB,True,True)
    with exclusive(directory(RUN)):
        if args.action=='start':
            result=execute(args)
        else:
            if args.action=='prepare':
                prepare()
            result=inspect()
        print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
