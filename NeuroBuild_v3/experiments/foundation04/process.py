"""Launch only pinned CAD scripts with declarative input, never generated Python.

Python's audit hook is a second check on the trusted scripts, not an OS sandbox.
Native BREP I/O bypasses that hook. Its paths are fixed in the trusted code, and
the launcher's file and hash checks also cover those files.
"""
import ctypes as ct
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import threading
import time


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LAB = ROOT / "runtime/foundations/04"
CAD = ROOT / ".tools/FreeCAD-26.3/FreeCAD_26.3-Windows-x86_64/bin/python.exe"
CAP = 2560 * 1024 * 1024
SOLIDS = {"o.brep", "j.brep", "k.brep", "u.brep"}
TARGETS = {"worker.py": SOLIDS | {"next.json", "engine-log.json"},
           "observe.py": {"observation.json"}}


BOOT = r"""
import sys
if sys.stdin.buffer.readline(4) != b'GO\n':
    raise SystemExit(73)
import os, pathlib
home=pathlib.Path(sys.executable).resolve().parent
sys.path.insert(0,str(home))
dll=os.add_dll_directory(str(home))
import FreeCAD,Part,MeshPart
import sys,os,runpy,json,math,re,operator,hashlib,pathlib,itertools,time
import types,pkgutil,builtins,io,tokenize
from pathlib import Path
script=sys.argv[1]
root=Path.cwd().resolve()
given=set(json.loads(sys.argv[2]))
outputs=set(json.loads(sys.argv[3]))
events=[]
sources={str(root/s) for s in given if s.endswith('.py')}
mods={'sys','os','json','math','re','operator','hashlib','pathlib','time','itertools',
      'FreeCAD','Part','MeshPart','engine','language'}
sys.path[:]=[str(root)]
def reject(what):
    events.append([what,'deny',False])
    raise PermissionError(what)
def audit(event,args):
    if event=='open':
        if isinstance(args[0],int):
            reject('descriptor')
        p=Path(os.fsdecode(args[0])).resolve()
        writing=bool(args[2] & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
        ok=p.parent==root and p.name in (outputs if writing else given)
        events.append([p.name,'write' if writing else 'read',ok])
        if not ok:
            raise PermissionError(p.name)
    elif event in ('os.scandir','os.listdir'):
        if not args[0] or Path(args[0]).resolve()!=root:
            reject(event)
    elif event in ('compile','exec'):
        name=args[1] if event=='compile' else args[0].co_filename
        if name not in sources:
            reject(event)
    elif event.startswith(('socket.','os.','subprocess.','ctypes.','winreg.','shutil.')) or event=='import':
        reject(event)
real_import=builtins.__import__
def limited(name,globals=None,locals=None,fromlist=(),level=0):
    if globals and globals.get('__file__') in sources and (level or name not in mods):
        reject('import '+name)
    return real_import(name,globals,locals,fromlist,level)
with open('access.json','x',encoding='utf8') as access:
    sys.addaudithook(audit)
    builtins.__import__=limited
    try:
        if script=='worker.py':
            for name in ('engine','language'):
                mod=types.ModuleType(name)
                mod.__dict__.update(runpy.run_path(str(root/(name+'.py')),run_name=name))
                sys.modules[name]=mod
        runpy.run_path(str(root/script),run_name='__main__')
    except Exception as exc:
        print(type(exc).__name__,str(exc)[:512],file=sys.stderr)
        raise SystemExit(74)
    finally:
        json.dump(events,access)
"""


class _JobLimits(ct.Structure):
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION for 64-bit Windows.
    _fields_ = [('process_time',ct.c_int64),('job_time',ct.c_int64),('flags',ct.c_uint32),
                ('minimum_ws',ct.c_size_t),('maximum_ws',ct.c_size_t),('active',ct.c_uint32),
                ('affinity',ct.c_size_t),('priority',ct.c_uint32),('schedule',ct.c_uint32),
                ('io',ct.c_uint64*6),('memory',ct.c_size_t),('job_memory',ct.c_size_t),
                ('peak',ct.c_size_t),('peak_job',ct.c_size_t)]


def _job():
    kernel = ct.WinDLL('kernel32',use_last_error=True)
    handle = ct.c_void_p
    kernel.CreateJobObjectW.argtypes = [handle,ct.c_wchar_p]
    kernel.CreateJobObjectW.restype = handle
    kernel.SetInformationJobObject.argtypes = [handle,ct.c_int,handle,ct.c_uint32]
    kernel.QueryInformationJobObject.argtypes = [handle,ct.c_int,handle,ct.c_uint32,handle]
    kernel.AssignProcessToJobObject.argtypes = [handle,handle]
    kernel.CloseHandle.argtypes = [handle]
    if ct.sizeof(_JobLimits)!=144:
        raise RuntimeError("64-bit Windows required")
    job = kernel.CreateJobObjectW(None,None)
    if not job:
        raise ct.WinError(ct.get_last_error())
    limits = _JobLimits(flags=0x2000|0x100|0x8,memory=CAP,active=1)
    if not kernel.SetInformationJobObject(job,9,ct.byref(limits),ct.sizeof(limits)):
        err = ct.get_last_error()
        kernel.CloseHandle(job)
        raise ct.WinError(err)
    return kernel, job


def _invoke(folder,command,timeout,report):
    private = folder/'private'
    private.mkdir()
    env = {k:v for k,v in os.environ.items()
           if k.upper() in ('SYSTEMROOT','WINDIR','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE')}
    env['PATH'] = str(CAD.parent)+os.pathsep+str(Path(os.environ['SystemRoot'])/'System32')
    for key in ('APPDATA','LOCALAPPDATA','FREECAD_USER_HOME','TEMP','TMP','USERPROFILE'):
        env[key] = str(private)
    kernel, job = _job()
    log = bytearray()
    child = reader = None
    try:
        child = subprocess.Popen(command,cwd=folder,env=env,stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        if not kernel.AssignProcessToJobObject(job, int(child._handle)):
            raise ct.WinError(ct.get_last_error())
        report.update(pid=child.pid,job=True,cap_mib=CAP>>20)
        def drain():
            while chunk:=child.stdout.read(8192):
                log.extend(chunk)
                del log[:-16384]
        reader=threading.Thread(target=drain,daemon=True)
        reader.start()
        child.stdin.write(b'GO\n')
        child.stdin.close()
        try:
            report['code']=child.wait(timeout)
        except subprocess.TimeoutExpired:
            report.update(code=-1,error='timeout')
        peak = _JobLimits()
        if kernel.QueryInformationJobObject(job,9,ct.byref(peak),ct.sizeof(peak),None):
            report['peak_mib']=round(peak.peak/(1<<20),2)
    finally:
        kernel.CloseHandle(job)
        if child:
            if child.poll() is None:
                child.kill()
            child.wait()
            if reader and reader.ident:
                reader.join()
            child.stdout.close()
            child.stdin.close()
        if log and report['code']:
            with (folder/'console.log').open('xb') as stream:
                stream.write(log)


def _read(path):
    st=path.lstat()
    if (not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or
            st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT or st.st_size>32<<20):
        raise ValueError('not a bounded local file')
    return sha256(path.read_bytes()).hexdigest()


def _launch(folder,script,timeout,sources):
    start=time.perf_counter()
    info=dict(code=-2,job=False,access_ok=False,unchanged=False)
    try:
        folder=Path(folder).resolve(strict=True)
        if not folder.is_relative_to(LAB) or not 0<timeout<=120:
            raise ValueError("invalid location or deadline")
        given={p.name:_read(p) for p in folder.iterdir()}
        data={'document.json','edit.json'} if script=='worker.py' else SOLIDS|{'expected.json'}
        if not set(given)<=set(sources)|data or any(given.get(k)!=_read(v) for k,v in sources.items()):
            raise ValueError('unexpected input or source mismatch')
        info['files']=given
        command=[str(CAD),'-I','-B','-c',BOOT,script,json.dumps(sorted(given)),json.dumps(sorted(TARGETS[script]))]
        _invoke(folder,command,timeout,info)
        info['unchanged']=all(_read(folder/k)==v for k,v in given.items())
        final={p.name:_read(p) for p in folder.iterdir() if p.name!='private'}
        events=json.loads((folder/'access.json').read_bytes())
        allowed=set(given)|TARGETS[script]|{'access.json','console.log'}
        info['access_ok']=(set(final)<=allowed and info['unchanged'] and
                           [script,'read',True] in events and all(v[2] is True for v in events))
    except Exception as exc:
        info.setdefault('error',type(exc).__name__+' '+str(exc)[:300])
    info['ms']=round((time.perf_counter()-start)*1000,2)
    return info


def run(folder:Path,script:str,timeout=25):
    if script not in TARGETS:
        raise ValueError('not an approved entry point')
    sources={script:HERE/script}
    if script=='worker.py':
        sources.update({'language.py':HERE/'language.py','engine.py':HERE.parent/'foundation03/engine.py'})
    return _launch(folder,script,timeout,sources)
