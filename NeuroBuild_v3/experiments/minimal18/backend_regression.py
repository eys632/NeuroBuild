"""Process-local adapter for synthetic backend tests. All IFC, shapes and volume subtraction in VM."""
import base64,inspect,json,os,sys,unittest,zlib
from contextlib import ExitStack
from types import SimpleNamespace as NS
from unittest.mock import patch
from uuid import uuid4
from threading import Lock
from .protocol import ROOT,LAB,ready,vm,digest,write

OPS="""import zlib,json,base64
import ifcopenshell.util.shape
from pathlib import Path
def unpack(s):return base64.b64decode(s)
def pack(s):return base64.b64encode(s).decode()
def parse(s):return ifcopenshell.file.from_string(unpack(s).decode())
def test_request(action,args):
    if action=='generate':return pack(generate(*args))
    if action=='extract':return extract(unpack(args[0]))
    if action=='move':return pack(move(unpack(args[0]),*args[1:]))
    if action=='windows':
        output,meshes=add_windows(unpack(args[0]),args[1])
        return [pack(output),meshes]
    if action=='convert':
        converted=ifcopenshell.util.unit.convert_file_length_units(parse(args[0]),args[1])
        return converted.to_string(),ifcopenshell.util.unit.calculate_unit_scale(converted)
    if action=='type':
        model=parse(args[0])
        items=[]
        for entity in model.by_type(args[1]):
            if args[1]=='IfcWindow':
                items.append(dict(OverallWidth=entity.OverallWidth,OverallHeight=entity.OverallHeight,
                                  Representation=True if entity.Representation is not None else None))
            elif args[1]=='IfcRelVoidsElement':
                items.append(dict(host=entity.RelatingBuildingElement.GlobalId))
            else:items.append(dict(id=entity.id()))
        return items
    if action=='subtract':
        def volume(x):
            model=parse(x[0])
            obj=model.by_guid(x[1])
            shape=ifcopenshell.geom.create_shape(ifcopenshell.geom.settings(),obj)
            return ifcopenshell.util.shape.get_volume(shape.geometry)
        return volume(args[0])-volume(args[1])
    raise AssertionError('unregistered operation')
try:result={'ok':test_request(*input_data)}
except ValueError as e:result={'error':str(e)}
Path('/work/candidate.ifc').write_bytes(Path('/job/input.ifc').read_bytes())
print(pack(zlib.compress(json.dumps(result,allow_nan=False).encode())))
"""
events=[]
transport=Lock()
def encode(x):return base64.b64encode(x).decode()
def rpc(op,*args):
    raw=json.dumps([op,args],ensure_ascii=False,allow_nan=False).encode()
    program="import json,zlib,base64\ninput_data=json.loads(zlib.decompress(base64.b64decode('"+encode(zlib.compress(raw))+"')))\n"+lib+'\n'+OPS
    # Keep two API writers concurrent; the existing broker has one VM service slot.
    with transport:
        ready()
        job=submit(program,base)
    events.append(dict(op=op,sha256=digest(program.encode()),job=job['job_id'],status=job['status'],ms=job['duration_ms']))
    if not (job['status']=='succeeded' and job['verification']['status']=='passed' and not job['resource_violation']
            and artifact(job['job_id'],'candidate.ifc')==base):
        raise RuntimeError(str(job.get('stderr') or job.get('error') or job['verification'])[-340:])
    data=json.loads(zlib.decompress(base64.b64decode(job['stdout'])))
    if 'error' in data:raise ValueError(data['error'])
    return data['ok']


class Volume:
    def __init__(self,row):self.row=row
    def __sub__(self,other):return rpc('subtract',self.row,other.row)


class Remote:
    def __init__(self,text,scale=None):
        self.text=text;self.value=encode(text.encode());self.scale=scale
    def to_string(self):return self.text
    def by_type(self,kind):
        return [NS(RelatingBuildingElement=NS(GlobalId=x['host'])) if 'host' in x else NS(**x)
                for x in rpc('type',self.value,kind)]
    def by_guid(self,key):return [self.value,key]


def main():
    global base,submit,artifact,lib
    sandbox=LAB/'regression'/uuid4().hex
    sandbox.mkdir(parents=True)
    os.environ['NEUROBUILD_RUNTIME_DIR']=str(sandbox)
    os.environ['NB_ISOLATED_CONTROLS']='1'
    from backend import ifc
    lib=inspect.getsource(ifc)
    submit=vm.run_code;artifact=vm.read_artifact
    ready()
    base=(LAB/'base.ifc').read_bytes()
    assert digest(base)==json.loads((LAB/'inputs.json').read_bytes())['sha256']
    def windows(content,wall_windows):
        raw,meshes=rpc('windows',encode(content),list(wall_windows))
        return base64.b64decode(raw),meshes
    def reject(*a,**kw):raise AssertionError('Prohibited host-side IFC operation')
    proxy=NS(file=NS(from_string=Remote),
        geom=NS(settings=object,create_shape=lambda _,ref:NS(geometry=ref)),
        util=NS(shape=NS(get_volume=Volume),
                unit=NS(convert_file_length_units=lambda m,u:Remote(*rpc('convert',m.value,u)),
                        calculate_unit_scale=lambda m:m.scale)))
    with ExitStack() as ctx:
        for obj,name,func in [
            (ifc,'generate',lambda name,objects:base64.b64decode(rpc('generate',name,objects))),
            (ifc,'add_windows',windows),
            (ifc,'extract',lambda raw:tuple(rpc('extract',encode(raw)))),
            (ifc,'move',lambda raw,*args:base64.b64decode(rpc('move',encode(raw),*args))),
            (ifc,'_parse',reject),(ifc.ifcopenshell,'open',reject),
            (ifc.ifcopenshell.geom,'create_shape',reject),(ifc.ifcopenshell.file,'from_string',reject)]:
            ctx.enter_context(patch.object(obj,name,func))
        suite=unittest.defaultTestLoader.discover(str(ROOT/'tests'))
        ctx.enter_context(patch.object(sys.modules['test_bim'],'ifcopenshell',proxy))
        result=unittest.TextTestRunner(verbosity=2).run(suite)
    write(sandbox/'backend.json',dict(events=events,tests=result.testsRun,passed=result.wasSuccessful(),
          skipped=len(result.skipped),library_sha=digest(lib.encode())))
    print('tests',result.testsRun,'guest jobs',len(events),sandbox)
    raise SystemExit(0 if result.wasSuccessful() and not result.skipped else 1)


if __name__=='__main__':main()
