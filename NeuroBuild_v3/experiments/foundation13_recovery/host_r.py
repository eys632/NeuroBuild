"""Bounded cold-device checks for an explicitly approved future session only."""
from contextlib import closing
import json
import subprocess
import sys
import time

from paths_r import HERE
from monitor_r import Inventory, FAILURE
from ledger_r import directory, save
from stage10 import require, encode
import local


def sample(out, phase):
    cfg = local.config()
    uid = cfg['gpu_uuid']
    snapshots = []
    pre = phase=='preflight'
    with closing(Inventory(out,phase)) as inv:
        for i in range(3 if pre else 1):
            if i:
                time.sleep(.45)
            cards = inv.read(uid)
            card = cards[uid]
            snapshots.append(dict(wall_ns=time.time_ns(),devices=cards))
            save(out/f'{i}.json',encode(snapshots[-1]))
            require(cfg['peer_uuid'] in cards and not card['compute'] and local.listener() is None,
                    'missing device, own compute or listener')
            require(not pre or card['total_mib']-card['mib']>=24000, 'insufficient free memory')
            require(card['index']==snapshots[0]['devices'][uid]['index'], 'changed index')
    return dict(port_free=True,card=snapshots[-1]['devices'][uid],wall_ns=snapshots[-1]['wall_ns'],
                samples=len(snapshots),uid=uid)


def probe(out, phase):
    """Bound the entire read in a separate process. Never retry a failed call."""
    require(phase in ('preflight','postflight'), 'invalid phase')
    directory(out,create=True)
    uid = local.config()['gpu_uuid']
    if phase=='preflight':
        cli = subprocess.run(['nvidia-smi','-i',uid,'--query-gpu=uuid,index','--format=csv,noheader'],
                             capture_output=True, timeout=5, stdin=subprocess.DEVNULL)
        save(out/'cli.txt',cli.stdout+cli.stderr)
        fields = [v.strip() for v in cli.stdout.decode().split(',')]
        require(cli.returncode==0 and len(fields)==2 and fields[0]==uid, 'device unavailable')
    code = ('import sys,json;from pathlib import Path;sys.path.insert(0,sys.argv[1]);'
            'import host_r;print(json.dumps(host_r.sample(Path(sys.argv[2]),sys.argv[3])))')
    p = subprocess.run([sys.executable,'-I','-B','-c',code,str(HERE),str(out),phase],
                       capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
    save(out/'check.log',p.stdout+p.stderr)
    require(p.returncode==0 and not (out/FAILURE).exists(),'inventory failed')
    result = json.loads(p.stdout)
    require(result['uid']==uid and (phase!='preflight' or int(fields[1])==result['card']['index']),
            'device identity inconsistent')
    return result
