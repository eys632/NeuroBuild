"""One clean process per design. No model, IFC, user document or server."""
from pathlib import Path
import sys, time, os, ctypes, json, hashlib, traceback, inspect
import FreeCAD as App
import Part
import direct, construct, verify

ROOT=Path(__file__).resolve().parent
V=App.Vector


def clock():
    return time.perf_counter_ns()/1e6


def memory():
    # PROCESS_MEMORY_COUNTERS: cb, PageFaultCount, PeakWorkingSetSize, WorkingSetSize, ...
    data=(ctypes.c_size_t*12)()
    assert ctypes.sizeof(ctypes.c_size_t)==8
    data[0]=72
    assert ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1),ctypes.byref(data),72)
    return [round(data[i]/2**20,3) for i in [1,2]]


def encode(obj):
    return json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf8')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(name, obj):
    with open(name,'xb') as f:
        f.write(encode(obj))


def export_mesh(path, value):
    v,faces=value
    with path.open('x',encoding='ascii',newline='\n') as file:
        for pt in v:
            file.write("v %.12g %.12g %.12g\n"%tuple(pt))
        for triangle in faces:
            file.write("f %d %d %d\n"%tuple(i+1 for i in triangle))


def negative(kind,g,name,p):
    if kind=='missing':
        return Part.makeCompound(construct.planar(g,name,p).Solids[:-1])
    if kind in ('open','flip','no_vertices'):
        vs,fs=direct.build(name,p)
        return (vs,fs[:-1] if kind=='open' else [tuple(reversed(fs[0])),*fs[1:]]) if kind!='no_vertices' else ([],fs)
    if kind in ('blind','film'):
        t=p['t']
        L,H=p['L'],p['H']
        wall=g.box((L,t,H),(-L/2,0,0))
        depth=80 if kind=='blind' else t-.25
        return g.cut(wall,g.push(g.circle(p['R'],(0,-1,H/2),construct.X,construct.Z),(0,depth+1,0)))
    if kind=='volume':
        a=construct.planar(g,name,p)
        return g.cut(a,g.box((700,500,400),(200,200,350)))
    if kind=='shift':
        return g.move(construct.planar(g,name,p),(85,0,0))
    raise KeyError(kind)


def run(config,res):
    name,p,arm=config['id'],config['p'],config['arm']
    omit=config.get('omit','')
    mode=config['mode']
    g=construct.Ops(omit)
    if mode=='transfer':
        import transfer
        ref=transfer.goal(name,p)
        execute=lambda:transfer.create(g,arm,name,p)
        source='transfer.create(g,arm,name,p)'
    else:
        ref=verify.target(name,p)
        if mode=='negative':
            execute=lambda:negative(config['fault'],g,name,p)
            source='negative(fault,g,name,p)'
        elif arm=='D':
            if config['variant']=='coarse':
                direct.N=32
                direct.M=4
            execute=lambda:direct.build(name,p)
            source='direct.build(name,p)'
        else:
            execute=lambda:construct.build(g,arm,name,p)
            source='construct.build(g,arm,name,p)'
    entry=f"arm={arm!r}\nname={name!r}\np={p!r}\n"+("" if arm=='D' else f"g=construct.Ops({omit!r})\n")+"result="+source
    res.update(command=entry,parameters=len(p),input_bytes=len(encode(dict(arm=arm,name=name,p=p))),
               command_bytes=len(entry.encode()),initial_mib=memory()[1])
    functions={}
    def trace(frame,event,arg):
        if event=='call' and frame.f_globals.get('__name__') in ('direct','construct','transfer'):
            co=frame.f_code
            if not co.co_name.startswith('<'):
                functions[co]=None
    res['phase']='generation'
    start=clock()
    try:
        sys.setprofile(trace)
        result=execute()
    finally:
        sys.setprofile(None)
        res.update(gen_ms=clock()-start,peak_gen_mib=memory()[0],after_gen_mib=memory()[1])
        code='\n'.join(inspect.getsource(co) for co in functions)
        res.update(code_lines=len(code.splitlines()),code_bytes=len(code.encode()))
        Path('used.py.txt').write_text(entry+'\n\n'+code,encoding='utf8')
        res['ops']=dict(g.count)
    if arm=='D':
        if config['variant']=='no_vertex':
            result=([],result[1])
        if config['variant']=='no_index':
            result=(result[0],[])
        res['ops']=dict(vertex=len(result[0]),triangle=len(result[1]))
        res['expanded_bytes']=len(encode(result))
    else:
        res['expanded_bytes']=len(encode(g.calls))
        write('commands.json',g.calls)
    res['phase']='save'
    shape=Path('final.obj' if arm=='D' else 'final.brep')
    start=clock()
    if arm=='D':
        if not result[0] or not result[1]:
            raise ValueError('indexed OBJ contract requires vertices and face indices')
        export_mesh(shape,result)
    else:
        result.exportBrep(str(shape))
    res['save_ms']=clock()-start
    res.update(saved=True,artifact=shape.name,file_bytes=shape.stat().st_size,sha256=sha(shape))
    res['phase']='audit'
    start=clock()
    obs=verify.audit(shape,ref)
    res['verify_ms']=clock()-start
    res['peak_all_mib']=memory()[0]
    mesh=obs.pop('mesh')
    write('geometry.json',mesh)
    res.update(obs)
    res['phase']='done'
    res['reason']=', '.join(k for k,v in obs['tests'].items() if not v) or '모든 표본 기준 통과'
    stages=[]
    for label,obj in g.samples:
        try:
            stages.append(dict(label=label,mesh=verify.display(*verify.topology(verify.triangulate(obj)))))
        except Exception as error:
            stages.append(dict(label=label+' · '+str(error),mesh=None))
    write('stages.json',stages)


if __name__=='__main__':
    cfg=json.loads(Path('task.json').read_bytes())
    summary=dict(config=cfg,passed=False,saved=False,valid=False,init_ms=(time.time_ns()-cfg['launch_ns'])/1e6,
                 version=[App.Version()[:3],Part.OCC_VERSION],phase='setup')
    try:
        assert summary['version']==[['26','3','0'],'8.0.2']
        run(cfg,summary)
    except Exception as err:
        traceback.print_exc()
        summary['reason']=summary['phase']+' · '+type(err).__name__+' '+str(err)[:300]
    write('score.json',summary)
