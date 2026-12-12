"""Guest-only API verification or syntax diagnostics. The caller prefixes bimkit and a JSON literal."""
import ast
import base64
import hashlib
import inspect
import json
import platform
from pathlib import Path

import shapely

request = json.loads(base64.b64decode(REQUEST_B64, validate=True))
path = Path("/job/input.ifc")
raw = path.read_bytes()
model = ifcopenshell.open(str(path), readonly=True)
s = Scene(model)
schema = ifcopenshell.ifcopenshell_wrapper.schema_by_name(model.schema)

# Hold actual, bound callables. The model never controls imports or these resolutions.
members = {"pose": pose, "model.by_guid": model.by_guid, "model.by_type": model.by_type,
           "model.create_entity": model.create_entity, "np.eye": np.eye, "np.linspace": np.linspace,
           "np.linalg.inv": np.linalg.inv, "shapely.Point": shapely.Point, "shapely.buffer": shapely.buffer,
           "ifcopenshell.util.element.get_psets": _element.get_psets,
           "ifcopenshell.util.element.get_container": _element.get_container,
           "ifcopenshell.api.root.create_entity": _root.create_entity,
           "ifcopenshell.api.geometry.assign_representation": _geometry.assign_representation,
           "ifcopenshell.api.geometry.edit_object_placement": _geometry.edit_object_placement,
           "ifcopenshell.api.spatial.assign_container": _spatial.assign_container,
           "ifcopenshell.api.feature.add_feature": _feature.add_feature,
           "ifcopenshell.api.feature.add_filling": _feature.add_filling}
members.update({"s."+k: getattr(s,k) for k in vars(Scene) if not k.startswith("_")})
signatures = {k:inspect.signature(v) for k,v in members.items()}

# The first token of each description is also a conservative static type tag.
specs = {
    "pose": "Matrix4. World XYZ m, degrees about Z. Input for s.place or s.product.",
    "model.by_guid": "Entity. Existing GlobalId string in this IFC. Read .Name or call s.bounds.",
    "model.by_type": "list[Entity]. Use item.GlobalId on each IfcRoot.",
    "model.create_entity": "Entity. Native IFC attributes and units.",
    "s.world": "Matrix4. NumPy. Read product transform, translation in m.",
    "s.bounds": "(vec3,vec3). lo,hi in m. world=False local, world=True world. Size=hi-lo.",
    "s.level": "Storey. Exact level Name for container. Use model.by_guid for a level GUID.",
    "s.translated": "Matrix4. Copy with world displacement, call s.place to commit.",
    "s.rotated": "Matrix4. Add degrees CCW about world Z at own origin. Use s.place.",
    "s.place": "None. Move existing product by absolute world Matrix4.",
    "s.property": "value|None. Read occurrence property.",
    "s.set_property": "None. Set scalar property, ordinary attributes use obj.Name etc.",
    "s.group": "IfcGroup. Supply list of products.",
    "s.box": "ShapeRep. Corner local (0,0,0). Pass straight to s.product.",
    "s.disk": "Profile. Local XY centre (0,0), radius m. Input to s.extrude.",
    "s.polygon": "Profile. List of local XY pairs in m. Input to s.extrude.",
    "s.extrude": "ShapeRep. Profile along local +Z. Use s.product.",
    "s.prism": "(ShapeRep,Matrix4). Input WORLD XY pairs, never a profile. Unpack both.",
    "s.mesh": "ShapeRep. Local XYZ m vertices and zero-based face loops.",
    "s.align_min": "Entity. Move product to world XYZ lower bounds.",
    "s.product": "Entity. NEW IfcElement with ShapeRep. Supply Matrix4 or world_min=XYZ. Container is level entity.",
    "s.feature": "Relationship. Relate two products. Subtraction requires crossing solid in world axes.",
    "s.fill": "Relationship. Connect an opening to a filling.",
    "np.eye":"ndarray. Square identity by default.",
    "np.linspace":"ndarray. retstep=True gives (values,step).",
    "np.linalg.inv":"ndarray. Matrix inverse.",
    "shapely.Point":"Point. import shapely explicitly.",
    "shapely.buffer":"Geometry. Scalar argument. import shapely explicitly.",
}


def signature_text(key):
    sig = signatures[key]
    if key in specs:
        sig = sig.replace(return_annotation=inspect.Signature.empty)
        return str(sig)+" -> "+specs[key]
    return str(sig)


def examples():
    # Only known operations on a disposable, in-memory clone. Nothing from request is executed.
    tmp = ifcopenshell.open(str(path))
    helper = Scene(tmp)
    project = tmp.by_type("IfcProject")[0]
    assert tmp.by_guid(project.GlobalId) == project
    T = pose(2., 3., 1., 90.)
    assert isinstance(T,np.ndarray) and T.shape == (4,4)
    assert np.allclose(T @ [1,0,0,1], [2,4,1,1])
    assert np.allclose(helper.translated(T, dx=1)[:3,3],[3,3,1])
    assert np.allclose(helper.rotated(T, -90)[:3,:3],np.eye(3))
    out = {"model.by_type":"items=model.by_type('IfcElement')",
           "model.by_guid":"obj=model.by_guid(guid)",
           "pose":"T=pose(2.,3.,1.,90.)",
           "s.translated":"new_T=s.translated(T,dx=1)",
           "s.rotated":"new_T=s.rotated(T,-90)"}
    assert isinstance(tmp.by_type("IfcElement"),list)
    xy = [(0.,0.),(1.,0.),(0.,1.)]
    profile=helper.polygon(xy)
    assert profile.is_a("IfcProfileDef")
    assert helper.disk(.1).is_a("IfcProfileDef")
    out.update({"s.polygon":"profile=s.polygon([(0.,0.),(1.,0.),(0.,1.)])",
                "s.disk":"profile=s.disk(.1)"})
    if helper.body is not None:
        body=helper.box(.1,.2,.3)
        assert body.is_a("IfcShapeRepresentation")
        assert helper.extrude(profile, .2).is_a("IfcShapeRepresentation")
        rep, transform = helper.prism(xy,.1,.2)
        assert rep.is_a("IfcShapeRepresentation") and transform.shape==(4,4)
        out.update({"s.box":"rep=s.box(.1,.2,.3)",
                    "s.extrude":"rep=s.extrude(profile,.2)",
                    "s.prism":"rep,T=s.prism(xy,.1,.2)"})
        if helper.storey is not None and tmp.schema == "IFC4":
            obj=helper.product("IfcBuildingElementProxy","probe",body,matrix=T)
            assert obj.is_a("IfcElement") and helper.place(obj,T) is None
            assert np.allclose(helper.world(obj),T,atol=1e-6)
            lo,hi=helper.bounds(obj,world=True)
            assert np.allclose(hi-lo,[.2,.1,.3],atol=1e-6)
            assert np.allclose(helper.bounds(obj)[1],[.1,.2,.3],atol=1e-6)
            out.update({"s.bounds":"lo,hi=s.bounds(obj,world=True)",
                        "s.world":"T=s.world(obj)",
                        "s.product":"obj=s.product(cls,name,rep,matrix=T)",
                        "s.place":"s.place(obj,T)"})
    return out


def catalogue():
    frames = {}
    physical = model.by_type("IfcElement")
    for e in (model.by_type("IfcBuildingStorey")+physical)[:64]:
        row={"type":e.is_a()}
        if e.ObjectPlacement and e.ObjectPlacement.is_a("IfcLocalPlacement"):
            row["T"]=s.world(e).round(7).tolist()
        if getattr(e, "Representation", None):
            try:
                row["local_m"]=[pt.round(6).tolist() for pt in s.bounds(e)]
            except (ValueError,RuntimeError):
                row["local_m"]=None
        frames[e.GlobalId]=row
    return dict(symbols={k:signature_text(k) for k in members}, examples=examples(), frames=frames,
                unit=s.scale, schema=model.schema, element_count=len(physical),
                versions={"python":platform.python_version(),"ifcopenshell":ifcopenshell.version,
                          "numpy":np.__version__,"shapely":shapely.__version__})


def symbol(node):
    # Bound path depth and work even on adversarial attribute chains.
    path=[]
    while isinstance(node,ast.Attribute) and len(path)<8:
        path.append(node.attr)
        node=node.value
    return ".".join([node.id,*reversed(path)]) if isinstance(node,ast.Name) else ""


INCOMPATIBLE = {
    "profile":{"ShapeRep","Matrix4","(ShapeRep,Matrix4)","None"},
    "representation":{"Profile","Matrix4","(ShapeRep,Matrix4)","None"},
    "xy":{"Profile","ShapeRep","(ShapeRep,Matrix4)","None"},
    "matrix":{"ShapeRep","Profile","(ShapeRep,Matrix4)","(vec3,vec3)"},
    "container":{"Profile","ShapeRep","Matrix4","str"},
    "obj":{"Profile","ShapeRep","Matrix4","(ShapeRep,Matrix4)","None","str"},
}


def diagnose(source, candidate_ids):
    errors,warnings=[],[]
    result=dict(source_sha256=hashlib.sha256(source.encode()).hexdigest(),errors=errors,warnings=warnings)
    lines=source.splitlines()
    def add(node,key,issue,hint="",warn=False):
        bucket=warnings if warn else errors
        if len(bucket)>=6:
            return
        n=getattr(node,"lineno",None) or 0
        bucket.append(dict(line=n,symbol=key[:96],issue=issue[:220],
                           call=lines[n-1].strip()[:210] if 0<n<=len(lines) else "",hint=hint[:220]))
    try:
        tree=ast.parse(source, filename="submission.py")
        # Compile without executing to detect contextual syntax errors such as bare return.
        compile(tree,"submission.py","exec")
    except (SyntaxError,ValueError,TypeError,RecursionError,OverflowError) as err:
        add(err,"python",str(err))
        return result

    nodes=list(ast.walk(tree))
    if len(nodes)>7000:
        add(tree,"python","AST beyond analysis limit",warn=True)
        return result
    names={}
    ids={e.GlobalId for e in model.by_type("IfcRoot")}
    assigns_id=any(isinstance(node,ast.Attribute) and isinstance(node.ctx,ast.Store)
                   and node.attr=="GlobalId" for node in nodes)
    disabled=set()

    def inferred(expr):
        if isinstance(expr,ast.Name):
            return names.get(expr.id,("",None))
        if isinstance(expr,ast.Constant):
            if expr.value is None:
                return "None",None
            if isinstance(expr.value,str):
                return "str",expr.value
        if isinstance(expr,ast.Call):
            key=symbol(expr.func)
            if key in specs and key.split(".")[0] not in disabled:
                return specs[key].split(".")[0],None
        return "",None

    def call(node,uncertain):
        key=symbol(node.func)
        if key.split(".")[0] in disabled or not key:
            return
        if key.startswith("s.") and key.count(".")==1 and key not in members:
            suggestion="pose is global. "+signature_text("pose") if key=="s.pose" else "Use a verified bound s method."
            add(node,key,"Unknown Scene method",suggestion,uncertain)
            return
        if key not in signatures or any(isinstance(a,ast.Starred) for a in node.args) or any(k.arg is None for k in node.keywords):
            return
        try:
            bound=signatures[key].bind(*node.args,**{k.arg:k.value for k in node.keywords}).arguments
        except TypeError as e:
            add(node,key,str(e),signature_text(key),uncertain)
            return
        if key.startswith("s."):
            for name,arg in bound.items():
                typ,_=inferred(arg)
                if typ in INCOMPATIBLE.get(name,set()):
                    add(node,key,f"Argument {name} received {typ}",signature_text(key),uncertain)
        if key=="s.product":
            if all(k not in bound or inferred(bound[k])[0]=="None" for k in ("matrix","world_min")):
                add(node,key,"Creation requires matrix or world_min. For lookup use model.by_guid.",signature_text(key),uncertain)
        if key=="model.by_guid":
            _,guid=inferred(next(iter(bound.values())))
            if guid is not None and guid not in ids:
                reason="Candidate-only GUID" if guid in candidate_ids else "GUID missing from original"
                add(node,key,reason+": "+guid,"Use a real GlobalId from this input revision.",
                    uncertain or assigns_id and guid not in candidate_ids)
        if key in ("s.product","model.by_type","model.create_entity"):
            _,name=inferred(next(iter(bound.values())))
            if name is not None:
                try:
                    decl=schema.declaration_by_name(name)
                    if decl is None:
                        raise RuntimeError()
                except RuntimeError:
                    add(node,key,"Unknown "+model.schema+" type: "+name,"Inspect the installed schema.",uncertain)

    for stmt in tree.body:
        simple=isinstance(stmt,(ast.Assign,ast.AnnAssign,ast.Expr))
        # Conditional flow, shadowing, dynamic attributes and helper scopes are advisory.
        nested=not simple or any(isinstance(x,(ast.BoolOp,ast.IfExp,ast.Lambda,ast.comprehension,ast.NamedExpr))
                                 for x in ast.walk(stmt))
        for node in ast.walk(stmt):
            if isinstance(node,ast.Call):
                call(node,nested)
        for node in ast.walk(stmt):
            if isinstance(node,ast.Name) and isinstance(node.ctx,(ast.Store,ast.Del)):
                names.pop(node.id,None)
                if node.id in {"s","model","pose","np","shapely","ifcopenshell"}:
                    disabled.add(node.id)
            if isinstance(node,ast.Attribute) and isinstance(node.ctx,ast.Store) and symbol(node).startswith("s."):
                disabled.add("s")
        if isinstance(stmt,(ast.Assign,ast.AnnAssign)):
            val=inferred(stmt.value)
            targets=stmt.targets if isinstance(stmt,ast.Assign) else [stmt.target]
            for tgt in targets:
                if isinstance(tgt,ast.Name):
                    names[tgt.id]=val
                elif isinstance(tgt,(ast.Tuple,ast.List)) and val[0]=="(ShapeRep,Matrix4)" and len(tgt.elts)==2:
                    for place,typ in zip(tgt.elts,("ShapeRep","Matrix4")):
                        if isinstance(place,ast.Name):
                            names[place.id]=(typ,None)
    return result


answer=catalogue() if request["operation"]=="catalog" else diagnose(request["source"],request["candidate_ids"])
answer["input_sha256"]=hashlib.sha256(raw).hexdigest()
print(json.dumps(answer,ensure_ascii=True,allow_nan=False,separators=(",",":")))
Path("/work/candidate.ifc").write_bytes(raw)
