"""Read-only release point comparison and evidence-safe historical regression entry points."""
import sys
def prior():
    import unittest, os
    os.environ["NB_ISOLATED_CONTROLS"]="1"
    from experiments.minimal17.protocol import LAB
    from experiments.minimal12 import test_api,test_physics
    class RegressionOnly:
        parent=LAB/'regression'
        def __truediv__(self,name):
            # The original immutable synthetic millimetre fixture is read from its original directory.
            if name.startswith('inputs/'):return LAB.parent/name
            if name.startswith('experiment12/'):return self.parent/name
            return LAB.parent/'experiment11'/name
    test_api.DATA=RegressionOnly()
    test_physics.RealGuest.old=RegressionOnly()
    suite=unittest.defaultTestLoader.loadTestsFromNames(['experiments.minimal12.test_'+name for name in ['api','agent','physics']]+['experiments.minimal13.test_safety']+['experiments.minimal14.test_'+name for name in ['control','evaluation','forensic','physics','transfer']])
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() and not result.skipped else 1)


def supplemental():
    import json
    from experiments.minimal17.protocol import LAB, ROOT, ready, vm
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

if __name__=='__main__':
    actions={'prior':prior,'supplemental':supplemental,
             'old':lambda:tests(["experiments.minimal15.test_evaluation","experiments.minimal15.test_format_study","experiments.minimal15.test_forensic","experiments.minimal15.test_transfer","experiments.minimal15.test_binding","experiments.minimal15.test_audit"]),
             'sixteen':lambda:tests(["experiments.minimal16.test_control","experiments.minimal16.test_evaluation","experiments.minimal16.test_fixtures","experiments.minimal16.test_forensic","experiments.minimal16.test_phrasing"])}
    actions['new']=lambda:tests(['experiments.minimal17.test_'+m for m in ('control','repair','dialogue','evaluation')])
    actions[sys.argv[1]]()
