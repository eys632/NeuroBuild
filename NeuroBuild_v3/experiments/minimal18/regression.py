"""Only tests that can keep every actual geometric operation in a verified VM."""
import sys
def supplemental():
    import json
    from .protocol import LAB, ROOT, ready, vm
    from scripts.agent import freeze_general as r
    p=ROOT/'docs/autonomous/generalization/release.json'
    old=json.loads(p.read_bytes())
    r.git("merge-base","--is-ancestor",old["git_head"],"HEAD")
    assert not r.git("diff","--name-only",old["git_head"],"HEAD","--",*r.SCOPE)
    for key, check in [('sources_sha256',r.sources),('ui_v2_sha256',r.assets),('ollama',r.model),('execution',r.settings)]:
     value=check()
     assert json.loads(json.dumps(value))==old[key], key
     print(key,'identical')
    s=old['sandbox']
    current=ready(True)
    raw=(LAB/'phase1.json').read_bytes()
    phase=json.loads(raw)
    assert phase['allPassed'] and phase['transport']==s['transport']
    assert s['vm_id']==current['vm_id'] and s['teardown']==current['teardown']
    assert s['service_guid']==str(vm.SERVICE_GUID) and s['protocol']==vm.VERSION
    assert s['ceilings']=={k:v for k,v in vars(vm).items() if k.startswith('MAX_')}
    assert s['limits']==vm.RunLimits().request()
    audit=vm.SANDBOX_ROOT/'dev-ssh'/s['audit']
    assert r.digest(audit.read_bytes())==s['audit_sha256']
    print('Guest current private Phase 1 smoke',phase['startedUTC'],'replaces expired freshness check for this supplemental comparison only. Official release unchanged.')


def tests(names):
    import unittest
    from .protocol import LAB
    suite=unittest.defaultTestLoader.loadTestsFromNames(names)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() and not result.skipped else 1)


def run():
    import os
    os.environ['NB_ISOLATED_CONTROLS']='1'
    from .protocol import LAB,core,ready
    from .bridge import isolated
    from experiments.minimal12 import test_api,test_physics
    class Redirect:
        parent=LAB/'regression'
        def __truediv__(self,key):
            if key.startswith('inputs/'):return LAB.parent/key
            if key.startswith('experiment12/'):return self.parent/key
            return LAB.parent/'experiment11'/key
    test_api.DATA=Redirect()
    test_physics.RealGuest.old=Redirect()
    names=[
        '12.test_api','12.test_physics',
        '12.test_agent.Controls.test_exit_guard','12.test_agent.Controls.test_history_on_real_error',
        '12.test_agent.Controls.test_stale_reference',
        '13.test_safety','14.test_control.Controls',
        '14.test_evaluation.Assumptions','14.test_forensic.FunctionTests',
        '15.test_format_study','16.test_control.SyntheticEntry','16.test_phrasing.Contracts',
        '17.test_control','17.test_dialogue','17.test_evaluation.MatchedStudy',
        '18.test_policy','18.test_intent','18.test_space','18.test_evaluation']
    # No stored measurement or mesh is re-evaluated by a host test.
    from experiments.minimal13 import test_safety
    core.DATA=LAB
    ready()
    from .bridge import LEDGER,thin
    from unittest.mock import patch
    def relocation(self,vector,request=None):
        text,ids,r=self.fixture()
        program=LEDGER+"""
text,ids,rec,vector=args
old=rec['measurement']['details']['original']['items'][ids[0]]
new=rec['measurement']['details']['candidate']['items'][ids[0]]
for bound in ('min','max'):
    new[bound]=[x+y for x,y in zip(old[bound],vector)]
answer=inspect(text,ids,rec)
"""
        return engine.rpc('relocation',program,[request or text,ids,thin(r),vector],r['measurement']['details']['candidate'])
    with isolated(True,[]) as engine,patch.object(test_safety.TestSelection,'relocation',relocation):
        tests(['experiments.minimal'+name for name in names])


if __name__=='__main__':
    (run if sys.argv[1]=='run' else supplemental)()
