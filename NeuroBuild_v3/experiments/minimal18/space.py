"""T arm only. Link guest operations and collect advisory caller telemetry, never geometry."""
from contextlib import contextmanager
import json
import re
from .protocol import HERE,core,digest

BODY=(HERE/'space_guest.py').read_text('utf8')
LINK_SHA=digest(BODY.encode())
HELP="""
For placement use the VM's prebound space object directly. No import. Supply real IFC entities.
Create the shape yourself with s.product(..., pose()) or pose(angle_deg=...), then use
space.place(obj, *, bottom=None, ref=None, offset=None, align='', gap=None, support=None, shift=None, frame=None, axes='XYZ', unit='m')
It translates in place, keeping rotation. Units m or mm, independent of native IFC units.
bottom=(x,y,z) absolute bottom face centroid, NOT corner. Use None for an unconstrained component.
ref=entity with offset=(dx,dy,dz) from its bottom centroid, align='Y' for equal Y centers,
gap=('X',signed_distance) for actual facing planes (+ toward +X, zero needs '+X' or '-X'),
support=entity to put the entire bottom on its TOP. This adds no membership relation.
shift=(dx,dy,dz) moves an original from its initial pose. frame=original_entity uses its INITIAL local
axes and origin, default world. Only axes=... may move, all others held. Fully constrain each allowed
axis, e.g. space.place(item, ref=other, align='Y', gap=('X',g), support=floor_entity)
or space.place(item, bottom=(x,y,None), support=floor_entity). Recompute only failing axes from
your reproduced design. Use one call per target. For moving references use one simultaneous
space.solve([dict(obj=a, ...),dict(obj=b, ref=a, ...)]) with the same keywords; order doesn't matter.
At most 8 calls of 1..8 targets. A refusal invalidates the trial. Use Python/IFC for unsupported geometry.
"""

def wrap(source):
    """Exactly one unprivileged design invocation, retaining the submitted source byte-for-byte."""
    stamp=digest(source.encode())
    return (core.bim_knowledge.LIBRARY+'\n'+BODY+"\nmodel=ifcopenshell.open('/job/input.ifc')\n"
            +"space=_space18=_Space18(Scene(model),"+repr(stamp)+","+repr(LINK_SHA)+")\ns=Scene(model)\n"
            +source+"\n_space18.finalize()\nmodel.write('/work/candidate.ifc')\n")


@contextmanager
def linked():
    """Scoped adapter for the single-thread study worker and its traceback mapping."""
    from experiments.root_cause_11 import minimal
    prior=minimal.wrap
    try:
        minimal.wrap=wrap
        yield
    finally:
        minimal.wrap=prior


def audit(source,runner=None):
    """A report about attempted tool use. Generated programs share stdout; never trust this as proof."""
    h=digest(source.encode())
    events=[];invalid=False
    runner=runner or {}
    for text in (runner.get('stdout') or '').splitlines():
        if not text.startswith('NB18|'):continue
        try:
            event=json.loads(text[5:])
            if (not isinstance(event,dict) or event.get('link')!=LINK_SHA or event.get('source')!=h
                or event.get('state') not in ('invoked','accepted','refused','closed','invalidated')
                or len(events)>=20):
                invalid=True
            else:events.append(event)
        except (ValueError,RecursionError):invalid=True
    invoked=[e for e in events if e['state']=='invoked']
    accepted=[e for e in events if e['state']=='accepted']
    refusals=[e for e in events if e['state']in ('refused','invalidated')]
    complete=bool(events and events[-1]['state']=='closed')
    if events:
        for i,event in enumerate(events):
            terminal=event['state'] in ('closed','invalidated')
            if terminal:
                if i!=len(events)-1 or i%2 or event.get('seq')!=i//2:invalid=True
            elif i%2==0:
                if event['state']!='invoked' or event.get('seq')!=i//2+1:invalid=True
            elif event['state'] not in ('accepted','refused') or event.get('seq')!=i//2+1:invalid=True
        if len(invoked)>8 or len(accepted)+sum(e['state']=='refused'for e in events)!=len(invoked):invalid=True

    proposed=bool(re.search(r'\bspace\s*\.\s*(?:place|solve)\s*\(',source))
    return dict(proposed=proposed,used=bool(invoked),calls=len(invoked),successful_calls=len(accepted),
                accepted=bool(invoked and complete and not invalid and not refusals and len(invoked)==len(accepted)),
                rejected=bool(refusals),incomplete=invalid or bool(invoked and not (complete or refusals)),
                events=events,source_sha256=h,link_sha256=LINK_SHA,
                advisory=True,trust='Caller telemetry only. Never use as an independent measurement.')
