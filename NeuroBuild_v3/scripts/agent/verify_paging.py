"""Real Hyper-V control for scene paging. Fixed development inputs only. No LLM and no web/production DB."""
from pathlib import Path
import json
import sys
import time
from types import SimpleNamespace
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend import autonomous_agent, bim_knowledge, open_delta, open_intent as spec, open_survey, sandbox_runner as vm
from backend.code_agent import digest, save, utc


# These programs run only inside the existing guest. GlobalIds are sorted across
# the two levels to place the rotated control at the end of the third page.
SEED = """
import ifcopenshell.api.aggregate as aggregate
import ifcopenshell.api.context as context
import ifcopenshell.api.project as project
import ifcopenshell.guid
from uuid import uuid5, NAMESPACE_URL

model = project.create_file(version='IFC4')
parent = _root.create_entity(model, ifc_class='IfcProject', name='Paging control')
import ifcopenshell.api.unit as _unit_api
length = _unit_api.add_si_unit(model, unit_type='LENGTHUNIT', prefix='MILLI')
_unit_api.assign_unit(model, units=[length])
ctx = context.add_context(model, context_type='Model')
context.add_context(model, context_type='Model', context_identifier='Body', target_view='MODEL_VIEW', parent=ctx)
s = Scene(model)
def spatial(parent, cls, label, z):
    item = _root.create_entity(model, ifc_class=cls, name=label)
    aggregate.assign_object(model, products=[item], relating_object=parent)
    s.place(item, pose(-4, -7, z))
    return item

site = spatial(parent, 'IfcSite', 'Site', 0)
building = spatial(site, 'IfcBuilding', 'Gallery', 0)
def key(text):
    return ifcopenshell.guid.compress(uuid5(NAMESPACE_URL, 'urn:neurobuild:pages:v1:' + text).hex)
ids = sorted(key('product-' + str(i)) for i in range(66))
for floor in range(2):
    storey = spatial(building, 'IfcBuildingStorey', f'Deck-{floor}', 3.6*floor)
    storey.Elevation = 3600.0*floor
    for slot in range(33):
        index = floor * 33 + slot
        position = pose(-4 + 2*(slot%11), -7 + 2*(slot//11), floor*3.6, 90 if index == 65 else 0)
        part = s.product('IfcFurniture', f'Item-{index:02}', s.box(0.6,0.3,0.7), position, container=storey)
        part.GlobalId = ids[index]
for entity in model.by_type('IfcRoot'):
    if not entity.is_a('IfcElement'):
        entity.GlobalId = key('root-' + str(entity.id()))
for rel in model.by_type('IfcRelContainedInSpatialStructure'):
    rel.RelatedElements = sorted(rel.RelatedElements,key=lambda v:v.GlobalId)
for rel in model.by_type('IfcRelAggregates'):
    rel.RelatedObjects = sorted(rel.RelatedObjects,key=lambda v:v.GlobalId)
model.header.file_name.time_stamp = '2026-12-12T00:00:00Z'
model.write('/work/candidate.ifc')
"""
INQUIRY = """
obj = model.by_guid(TARGET)
lo, hi = s.bounds(obj,world=True)
print(json.dumps(dict(guid=obj.GlobalId,position=s.world(obj).round(6).tolist(),
    bounds=[lo.round(6).tolist(),hi.round(6).tolist()],api=str(inspect.signature(s.place)),
    attributes=attributes(obj.is_a()))))
"""
EDIT = """
model = ifcopenshell.open('/job/input.ifc')
s = Scene(model)
obj = model.by_guid(TARGET)
s.place(obj, s.translated(s.world(obj),dx=0.4))
model.write('/work/candidate.ifc')
"""


class FixedInquiry(autonomous_agent.Job):
    """Only supply the reviewed investigation. Reuse actual budgets, event storage, wrappers and VM."""
    def ask(self, model, stage, prompt, data, limit):
        assert stage == 'investigate' and not self.result.get('investigations')
        return "```python\nTARGET = " + repr(self.case['selected_ids'][0]) + INQUIRY + "```"


def run(work, report):
    def note(stage, job_id, expected=None):
        rec = vm.get_job(job_id)
        report['jobs'][stage] = dict(job_id=job_id, duration_ms=rec['duration_ms'], status=rec['status'],
                                     verification=rec['verification']['status'])
        save(work / 'report.json', report)
        assert rec['status']=='succeeded' and not rec['warnings'], rec
        data = vm.read_artifact(job_id, 'candidate.ifc')
        scene = json.loads(vm.read_artifact(job_id, 'scene.json'))
        assert len(scene['objects'])==66 and not scene['warnings']
        if expected is not None:
            assert data == expected, stage
        report['jobs'][stage].update(sha256=digest(data), bytes=len(data), identical=expected is not None)
        return data, {o['id']:o for o in scene['objects']}

    def make(stage, script, raw=None):
        autonomous_agent.check_isolation()
        program = bim_knowledge.LIBRARY + '\n' + script
        (work / (stage + '.py')).write_bytes(program.encode())
        return note(stage, vm.run_code(program, raw)['job_id'])

    report['preflight'] = autonomous_agent.check_isolation()
    original, scene = make('seed', SEED)
    target = max(scene)
    assert scene[target]['name']=='Item-65'
    case = dict(input_ifc=original, input_sha256=digest(original), revision='paging@1', selected_ids=[target],
                previous=[], request='선택한 가구를 X축으로 40cm 이동해줘.', conditions='Development control only')
    job = FixedInquiry(case, work, SimpleNamespace(identity={'source':'developer-control'}), seed=None, library=True)
    report['job'] = job.job_id
    facts = open_survey.survey(job)
    save(work / 'survey.json', facts)
    assert facts['schema']=='IFC4' and facts['scale']==0.001 and len(facts['levels'])==2
    assert [x['z'] for x in facts['levels']]==[0,3.6]
    assert [x['elevation'] for x in facts['levels']]==[0,3.6]
    assert [o['guid'] for o in facts['objects']]==sorted(scene) and facts['total']==66
    pages = []
    for number, probe in enumerate(facts['probes']):
        page = json.loads(vm.get_job(probe)['stdout'])
        pages.append([page['offset'],len(page['objects'])])
        note('page-' + str(number+1), probe, original)
    assert pages == [[0,32],[32,32],[64,2]]
    for n, obj in enumerate(facts['objects']):
        floor, slot = divmod(n,33)
        x, y, z = 2*(slot%11)-4, 2*(slot//11)-7, floor*3.6
        assert obj['storey']==facts['levels'][floor]['guid'] and obj['name']==f'Item-{n:02}'
        assert obj['min']==[x-(0.3 if n==65 else 0),y,z]
        assert obj['max']==[x+(0 if n==65 else 0.6),y+(0.6 if n==65 else 0.3),round(z+0.7,6)]
    summary = spec.summary(case, facts)
    rows = summary['world_m_class_name_level_min_max']
    assert summary['selected']==['E65'] and next(iter(rows))=='E65'
    assert rows['E65']==['IfcFurniture','Item-65','L1',[15.7,-3,3.6],[16,-2.4,4.3]]
    report.update(pages=pages, summary=summary, target=target, versions=facts['versions'])
    measured = open_survey.investigate(job,summary)
    inquiry, = job.result['investigations']
    note('inquiry', inquiry['job_id'], original)
    data = json.loads(measured['observation'])
    assert data['guid']==target and data['bounds']==rows['E65'][3:]
    assert data['position']==[[0,-1,0,16],[1,0,0,-3],[0,0,1,3.6],[0,0,0,1]]
    assert 'GlobalId' in data['attributes'] and 'matrix' in data['api']
    report['inquiry'] = data
    assert not job.result['calls'] and job.lookups==4
    job.result.update(status='control_investigation_complete',finished_at=utc())
    job.persist()

    intent = dict(goal=case['request'],requirements=[case['request']],investigate='placement',api='place',action='design',
                  targets=[dict(quote='선택한 가구',role='가구',op='edit',count=1,ifc_class='IfcFurniture',
                                existing='E65',reference='',relation='',footprint='independent',physical_form='기존 형상')])
    plan = dict(assumptions=[],target_0=[dict(delta=[0.4,0,0],rotation_deg=0,new_name='')])
    rule = spec.compile_rule(case,facts,intent,plan)
    assert rule['items'][0]['guid']==target
    contract = {k:case[k] for k in ('input_sha256','revision','selected_ids','request','previous')}
    contract.update(rule=rule, source='developer-control')
    case.update(contract=contract,contract_sha256=spec.digest(contract),checker_sha256=open_delta.checker_digest())
    report.update(contract=contract, contract_sha256=case['contract_sha256'])
    save(work / 'report.json', report)
    time.sleep(3)  # Leave a gap for concurrent web trials before starting the final three guest jobs.
    candidate, after = make('edited', 'TARGET = ' + repr(target) + EDIT, original)
    assert set(scene)==set(after) and all(scene[k]==after[k] for k in scene if k!=target)
    assert abs(after[target]['x'] - scene[target]['x'] - 0.4) < 1e-6
    verdict = report['verdict'] = open_delta.validate(case,candidate)
    save(work / 'report.json', report)
    assert verdict['passed'] and open_delta.evidence_valid(rule,[target],verdict), verdict
    note('baseline',verdict['baseline_job_id'],original)
    note('checker',verdict['checker_job_id'],candidate)
    assert len({row['job_id'] for row in report['jobs'].values()})==8
    assert vm.read_artifact(report['jobs']['seed']['job_id'],'candidate.ifc')==original
    report.update(passed=True, unchanged_others=65)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Run with assertions enabled.')
    work = ROOT / 'runtime/generalization' / ('paging-' + uuid4().hex)
    work.mkdir(parents=True)
    print(work,flush=True)
    report = dict(started=utc(), model_calls=0, source='fixed development control', passed=False, jobs={},
                  script_sha256=digest(Path(__file__).read_bytes()), library_sha256=bim_knowledge.LIBRARY_HASH)
    try:
        run(work, report)
    finally:
        report['finished'] = utc()
        save(work / 'report.json', report)
    print('Paging control passed', report['target'], report['pages'])
