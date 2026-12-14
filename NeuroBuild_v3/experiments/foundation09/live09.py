"""Dedicated service identity and unrelated one-shot smoke only. No main collection CLI."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET

from compat09 import LAB, encode, digest, transport
from contract09 import MODEL, DIGEST
from collector09 import _exchange
from linux09 import _directory, _publish

TOOLS = LAB/'tools/ollama'
EXE = TOOLS/'bin/ollama'
MODELS = LAB/'models'
HOST, PORT = '127.0.0.1',11506
VERSION = '0.40.21'


def check(value,why):
    if not value:
        raise RuntimeError(why)


def config():
    pin = LAB/'device.json'
    check(pin.resolve(strict=True)==pin and pin.stat().st_uid==os.getuid(),'untrusted GPU assignment')
    approved = LAB/'device.sha256'
    check(approved.resolve(strict=True)==approved and approved.stat().st_uid==os.getuid() and
          digest(pin.read_bytes())==approved.read_text().strip(),'device assignment drift')
    uid = json.loads(pin.read_bytes())['uuid']
    check(bool(re.fullmatch('GPU-[a-f0-9-]{36}',uid)), 'one physical device required')
    return dict(CUDA_VISIBLE_DEVICES=uid,OLLAMA_HOST=f'{HOST}:{PORT}',OLLAMA_CONTEXT_LENGTH='16384',
                OLLAMA_NUM_PARALLEL='1',OLLAMA_MAX_LOADED_MODELS='1',OLLAMA_NO_CLOUD='1',
                OLLAMA_MODELS=str(MODELS),OLLAMA_VULKAN='0', VK_DRIVER_FILES=str(LAB/'no-vulkan'))


def gpu_rows(kind,fields):
    out = subprocess.check_output(['/usr/bin/nvidia-smi','--query-'+kind+'='+fields,
                                   '--format=csv,noheader,nounits'],text=True,timeout=6)
    return [[v.strip() for v in ln.split(',')] for ln in out.splitlines() if ln.strip()]


def device():
    uid = config()['CUDA_VISIBLE_DEVICES']
    row, = [r for r in gpu_rows('gpu','uuid,index,name,driver_version,memory.total,memory.used,utilization.gpu')
            if r[0]==uid]
    check('RTX 5090' in row[2], 'GPU mismatch')
    return dict(uuid=uid,index=int(row[1]),name=row[2],driver=row[3],total_mib=int(row[4]),
                used_mib=int(row[5]),util=int(row[6]))


def listener():
    lines = subprocess.check_output(['/usr/bin/ss','-H','-lntp','sport = :11506'],text=True).splitlines()
    if not lines:
        return None
    check(len(lines)==1 and lines[0].split()[3]==f'{HOST}:{PORT}', 'unexpected listener')
    owners = re.findall(r'pid=(\d+)',lines[0])
    check(len(owners)==1,'unknown service owner')
    pid = int(owners[0])
    proc = Path('/proc')/str(pid)
    check(proc.stat().st_uid==os.getuid() and (proc/'exe').resolve(strict=True)==EXE and
          (proc/'cmdline').read_bytes().split(b'\0')[:2]==[os.fsencode(EXE),b'serve'],'unexpected service')
    environ = (proc/'environ').read_bytes().split(b'\0')
    check(all(os.fsencode(f'{k}={v}') in environ for k,v in config().items()),'service configuration')
    return pid


def get(endpoint, pid):
    check(endpoint in ('version','tags','ps') and pid and listener()==pid,'unverified destination')
    client = http.client.HTTPConnection(HOST,PORT,timeout=5)
    try:
        client.request('GET','/api/'+endpoint)
        res = client.getresponse()
        check(res.status==200, 'endpoint unavailable')
        return json.loads(res.read(1<<20))
    finally:
        client.close()


def identity(pid):
    check(get('version',pid)['version']==VERSION,'version mismatch')
    tag, = [x for x in get('tags',pid)['models'] if x['name']==MODEL]
    check(tag['digest']==DIGEST and tag['details']['quantization_level']=='Q4_K_M','unexpected model')
    return dict(version=VERSION,model=MODEL,digest=DIGEST,quantization='Q4_K_M',bytes=tag['size'])


def belongs(pid, parent):
    for _ in range(6):
        path = Path('/proc')/str(pid)
        if pid<=1 or path.stat().st_uid!=os.getuid():
            return False
        if pid==parent:
            return True
        pid = int((path/'stat').read_text().rsplit(')',1)[1].split()[1])
    return False


def cuda_only():
    library = TOOLS/'lib/ollama'
    check(library.resolve(strict=True)==library, 'library redirect')
    check(not any('vulkan' in str(path).lower() for path in library.rglob('*')),
          'non-CUDA GPU plugin installed')
    check(all(p.name in ('cuda_v12','cuda_v13') for p in library.iterdir() if p.is_dir()),
          'unexpected device plugin')


def discovery(pid):
    """Fail closed before loading. A CUDA filter alone does not prevent Vulkan discovery."""
    cuda_only()
    check(listener()==pid,'unexpected service PID')
    logfile = (Path('/proc')/str(pid)/'fd/2').resolve(strict=True)
    check(logfile.is_relative_to(LAB) and logfile.name=='serve.log','unverified startup log')
    gpu = device()
    for _ in range(80):
        log = logfile.read_text(errors='replace')
        if 'vram-based default context' in log or 'default context' in log:
            break
        time.sleep(.2)
    check('default context' in log, 'discovery incomplete')
    entries = [line for line in log.splitlines() if 'msg="inference compute"' in line]
    check(len(entries)==1 and 'library=CUDA ' in entries[0] and
          'filter_id='+gpu['uuid']+' ' in entries[0], 'GPU inventory must be one assigned CUDA device')
    return entries[0]


def process_rows():
    # Include graphics contexts, which are absent from --query-compute-apps.
    tree = ET.fromstring(subprocess.check_output(['/usr/bin/nvidia-smi','-q','-x'],timeout=6))
    for gpu in tree.findall('gpu'):
        check(gpu.find('processes') is not None, 'missing GPU process data')
        for process in gpu.findall('processes/process_info'):
            yield gpu.findtext('uuid'),int(process.findtext('pid')),process.findtext('type')


def allocations(pid):
    # Track service descendants even during load, while /api/ps can still be empty.
    uid = config()['CUDA_VISIBLE_DEVICES']
    own = []
    for gpu,process,kind in process_rows():
        try:
            if belongs(process,pid):
                check(gpu==uid and 'G' not in kind, 'unauthorized GPU or graphics context')
        except (ProcessLookupError,FileNotFoundError):
            continue
    for gpu,p,m in gpu_rows('compute-apps','gpu_uuid,pid,used_memory'):
        try:
            if not belongs(int(p),pid):
                continue
        except (ProcessLookupError,FileNotFoundError):
            continue
        check(gpu==uid, 'out-of-scope device allocation')
        if int(p)!=pid:
            own.append((int(p),int(m)))
    return own


def observe(pid):
    own = allocations(pid)
    current = get('ps',pid)['models']
    if not current:
        return None
    item, = current
    check(item['digest']==DIGEST and item['context_length']==16384 and item['size_vram']>0,
          'context, digest or VRAM mismatch')
    gpu = device()
    if not own:
        return None
    runner,mem = max(own,key=lambda x:x[1])
    check(mem>0 and runner!=pid and (Path('/proc')/str(runner)/'exe').resolve(strict=True).is_relative_to(TOOLS),
          'unverified inference child')
    return dict(serve=pid,runner=runner,runner_mib=mem,gpu=gpu,ps=item,at=time.time())


def guard():
    pid = listener()
    check(pid is not None, 'no implementation server')
    discovery(pid)
    identity(pid)
    return observe(pid) is not None


def launch(root):
    cuda_only()
    check(listener() is None,'port in use')
    gpu = device()
    check(not any(uid==gpu['uuid'] for uid,_ in gpu_rows('compute-apps','gpu_uuid,pid')),
          'assigned device occupied')
    check(EXE.resolve(strict=True)==EXE and MODELS.resolve(strict=True)==MODELS,'linked service')
    manifest = MODELS/'manifests/registry.ollama.ai/library/qwen3.5/27b'
    check(digest(manifest.read_bytes())==DIGEST,'manifest hash')
    private = _directory(LAB/'service-home')
    _directory(LAB/'no-vulkan')
    env = dict(HOME=str(private),TMPDIR=str(_directory(LAB/'tmp')),XDG_CACHE_HOME=str(_directory(LAB/'cache')),
               LANG='C.UTF-8',PATH='/usr/bin:/bin',CUDA_CACHE_PATH=str(_directory(LAB/'cache/cuda')),
               **config())
    with (root/'serve.log').open('xb') as log:
        proc = subprocess.Popen([EXE,'serve'],env=env,cwd=private,stdout=log,stderr=subprocess.STDOUT,
                                start_new_session=True, stdin=subprocess.DEVNULL)
    for _ in range(80):
        if proc.poll() is not None:
            raise RuntimeError('service exited, see local serve.log')
        if listener()==proc.pid:
            return proc
        time.sleep(.25)
    raise RuntimeError('listener not ready')


def stop_owned(child,root):
    if child and child.poll() is None and listener()==child.pid:
        child.terminate()
        child.wait(timeout=45)
        check(listener() is None,'listener still present')
        _publish(root/'stopped.json',encode(dict(owned_pid=child.pid,stopped=True)))


def smoke(inspect_only=False):
    root = _directory(LAB/'pilot'/uuid.uuid4().hex)
    print('pilot',root,flush=True)
    pid = listener()
    child = None
    if not pid:
        child = launch(root)
        pid = child.pid
    try:
        inventory = discovery(pid)
        _publish(root/'inventory.json',encode(inventory))
        meta = identity(pid)
        _publish(root/'identity.json',encode(dict(**meta,serve=pid,device=device())))
        if inspect_only:
            print('CUDA inventory verified without loading',meta)
            return
        messages = [dict(role='user',content='기능 점검입니다. 무지개의 일곱 빛깔을 한국어와 영어로 나열해 주세요. 다른 설명은 생략해 주세요.')]
        body = encode(transport.payload(MODEL,messages,47))
        _publish(root/'request.json',body)
        start = time.time()
        _publish(root/'dispatch.json',encode(dict(start=start,sha=digest(body),calls=1)))
        samples = []
        with ThreadPoolExecutor(max_workers=1) as pool:
            request = pool.submit(_exchange,body)
            try:
                while not request.done():
                    snapshot = observe(pid)
                    if snapshot and not request.done():
                        samples.append(snapshot)
                    time.sleep(.45)
            except BaseException:
                # Terminate an owned service before the executor waits for pending I/O.
                stop_owned(child,root)
                _publish(root/'interrupted.json',encode(dict(samples=samples,uncertain=True)))
                raise
            header,raw = request.result()
        _publish(root/'response.json',raw)
        _publish(root/'probes.json',encode(samples))
        _publish(root/'http.json',encode(header))
        check(header.get('status')==200,'smoke HTTP failure')
        parsed,_ = transport._parse(MODEL,200,raw)
        check(parsed['stage']=='ok' and not parsed['thinking_present'] and parsed['eval_count']>0,'invalid reply')
        active = [x for x in samples if x['gpu']['util']>0]
        check(active and guard(), 'no verified in-flight GPU evidence')
        proof = dict(identity=meta,call=parsed,device=active[-1],samples=len(samples),active=len(active),
                     request=digest(body),response=digest(raw),port=PORT,owns=child is not None)
        _publish(root/'proof.json',encode(proof))
        print('verified',meta,active[-1]['gpu'],pid,active[-1]['runner'],len(active),parsed['eval_count'])
    finally:
        stop_owned(child,root)


if __name__=='__main__':
    if sys.argv[1:] not in (['inventory'],['smoke']):
        raise SystemExit('Only explicit smoke is supported')
    smoke(sys.argv[1]=='inventory')
