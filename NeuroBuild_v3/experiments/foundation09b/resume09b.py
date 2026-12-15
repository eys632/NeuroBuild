"""Recover a completed pilot whose utilization peak only appeared in the parallel sampler.

Never repeat an inference. Verify the original evidence, preload without any messages
on a clean service, verify live isolation again and use the unchanged sealed dispatcher.
"""
from datetime import datetime
import sys

from phase09b import (ROOT, encode, parse, read, require, sha, inputs, folder, save, stamp, exclusive)
from run09b import adapter, equipment, monitor, resources, allowed, check_service, dispatch, main
from collector09 import _exchange, _record


def pilot_proof(window):
    service = ROOT/'service'
    p, = list((ROOT/'pilot').iterdir())
    uid = window['device']
    request = read(p/'request.json')
    response = read(p/'response.json')
    meta = parse(read(p/'dispatch.json'))
    ident = parse(read(p/'identity.json'))
    http = parse(read(p/'http.json'))
    info = _record(http,response)
    require(meta['calls']==1 and meta['sha']==sha(request) and len(parse(request)['messages'])==1
            and info['stage']=='ok' and not info['thinking_present'] and info['output']>0
            and info['model_digest']==ident['digest'], 'pilot incomplete')
    start, end = meta['start'], datetime.fromisoformat(parse(response)['created_at'][:26]+'+00:00').timestamp()
    probes = parse(read(p/'probes.json'))
    last = probes[-1]
    server, runner = last['serve'],last['runner']
    require(server!=runner and ident['serve']==server==parse(read(service/'stopped.json'))['owned_pid']
            and ident['device']['uuid']==uid, 'service chain')
    require(all(x['serve']==server and x['runner']==runner and x['gpu']['uuid']==uid
                and x['ps']['context_length']==16384 and x['ps']['digest']==ident['digest']
                and x['runner_mib']>0 and start<=x['at']<=end for x in probes), 'in-flight identity')
    log = read(service/'serve.log').decode(errors='replace')
    require('offloaded 65/65 layers to GPU' in log and 'using device CUDA0' in log and
            'using device Vulkan' not in log and log.count('POST     "/api/chat"')==1, 'backend')
    records = [parse(line) for line in read(service/'pilot.jsonl').splitlines()]
    require(all(len(r['devices'])==2 and uid in r['devices'] and
                all(pid==runner or (r['at']<probes[0]['at'] and mib<=16) for pid,mib in r['owned']) for r in records), 'monitor drift')
    busy = [r for r in records if r['devices'][uid]['util']>0 and r['owned']]
    loading = [r for r in busy if start<=r['at']<=end]
    peak = max(busy,key=lambda r:r['devices'][uid]['util'])
    require(loading and end-1<=peak['at']<=end+1 and peak['owned']==[[runner,last['runner_mib']]]
            and peak['at']-last['at']<1, 'independent process and utilization evidence')
    return dict(pilot_sha=sha(response),header=http,started=start,finished=end,runner=runner,serve=server,
                samples=len(probes),active_probes=sum(x['gpu']['util']>0 for x in probes),
                active_parallel_during_request=loading,peak=peak,peak_delay_s=peak['at']-end,
                context=last['ps']['context_length'],digest=ident['digest'],prompt=info['prompt'],
                output=info['output'],status='parallel evidence, original smoke check failed')


def resume(window):
    root = ROOT/'service/main'
    require(allowed(window) and not root.exists() and not (ROOT/'collector').exists(),
            'collection already started or no window')
    frozen, targets = inputs()
    config = equipment(frozen)
    proof = pilot_proof(window)
    require(config['CUDA_VISIBLE_DEVICES']==window['device'], 'device')
    live = adapter()
    require(live.listener() is None,'existing service')
    folder(root)
    save(root/'pilot-review.json',proof)
    save(root/'before.json',resources('preload-before'))
    proc = live.launch(root)
    try:
        with monitor.Monitor(root,'preload',proc):
            inventory = live.discovery(proc.pid)
            ident = live.identity(proc.pid)
            require(ident['digest']==proof['digest'] and not live.get('ps',proc.pid)['models'], 'initial state')
            save(root/'inventory.json',dict(inventory=inventory,identity=ident,pid=proc.pid))
            body = dict(model=live.MODEL,messages=[],stream=False,keep_alive='15m',options={'num_ctx':16384})
            save(root/'preload.json',body)
            require(allowed(window) and live.listener()==proc.pid,'preload guard')
            header, data = _exchange(encode(body))
            save(root/'preload-http.json',header)
            from phase09b import publish
            publish(root/'preload-response.json',data)
            message = parse(data)
            require(header.get('status')==200 and message['done'] is True and message['done_reason']=='load'
                    and not message.get('eval_count') and not message.get('prompt_eval_count')
                    and not message.get('message',{}).get('content'), 'not a load-only operation')
            baseline = check_service(live,proc)
            require(live.guard() and baseline['ps']['digest']==proof['digest'] and
                    baseline['ps']['context_length']==proof['context'], 'separation')
            save(root/'loaded.json',resources('preload-ready',proc.pid))
            save(root/'baseline.json',baseline)
            save(ROOT/'service/baseline.json',baseline)
            print(stamp(),'verified fresh load without generation',proc.pid,baseline['runner'],
                  baseline['gpu'],flush=True)
        with monitor.Monitor(root,'collect',proc):
            dispatch(root,window,live,proc,baseline,frozen,targets)
    finally:
        live.stop_owned(proc,root)
        save(root/'after.json',resources('after'))
    require(live.listener() is None and not live.allocations(proc.pid),'service cleanup')
    print(stamp(),'service released',flush=True)
    main('evaluate')


if __name__=='__main__':
    with exclusive():
        window = parse(read(ROOT/'window.json'))
        if sys.argv[1:]==['inspect']:
            print(pilot_proof(window))
        elif sys.argv[1:]==['resume-before-first']:
            resume(window)
        else:
            raise SystemExit('No default action')
