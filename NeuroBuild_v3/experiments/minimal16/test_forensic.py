"""Mechanical checks and separate, local-only playback of the 15 archive."""
import subprocess
import sys
import unittest
from . import forensic as f


class FrameTest(unittest.TestCase):
    def test_yaw_translation_and_nonmetre_input(self):
        t = [[0,-1,0,5],[1,0,0,-1],[0,0,1,4],[0,0,0,1]]
        self.assertEqual(f.map_point(t,[2000,500,0],0.001),[4.5,1,4])
        goal = [4,3,6]
        origin = f.origin_for(t,[2000,500,0],goal,0.001)
        self.assertEqual(origin,[4.5,1,6])
        for row,value in zip(t,origin):
            row[3]=value
        self.assertEqual(f.map_point(t,[2,.5,0]),goal)

    def test_origin_bounds_and_floor_are_independent(self):
        t = [[1,0,0,10],[0,1,0,20],[0,0,1,0],[0,0,0,1]]
        self.assertEqual(f.origin_for(t,[0,0,0],[10,20,0]),[10,20,0])
        self.assertEqual(f.origin_for(t,[2,1,0],[10,20,0]),[8,19,0])
        self.assertEqual(f.origin_for(t,[2,1,.5],[10,20,0]),[8,19,-.5])
        self.assertEqual(f.origin_for(t,[-2,-1,0],[10,20,0]),[12,21,0])


class PredesignTest(unittest.TestCase):
    def test_classifier_never_uses_result(self):
        sample = dict(intent=dict(warnings=['unsupported grant: test rotation'],requirements=[]))
        r = f.classify15(sample)
        self.assertTrue(r['blocked'])
        self.assertEqual(r['state'],'warning')
        self.assertIn(f.EMPTY,r['reasons'])
        sample.update(verified=True,attempts=[dict(action='finish')],normal=True,selected_met=True)
        self.assertEqual(f.classify15(sample),r)
        sample['intent']['warnings']=[]
        self.assertEqual(f.classify15(sample)['state'],'empty')
        for metric in ['count','unknown']:
            sample['intent']['requirements']=[dict(metric=metric)]
            self.assertTrue(f.classify15(sample)['blocked'])
        sample['intent']['requirements']=[dict(metric='name')]
        self.assertEqual(f.classify15(sample)['state'],'open')

    @unittest.skipUnless((f.OUT/'audit.json').exists() and (f.OLD/'sealed.json').exists(),'requires local archive')
    def test_archived_integration(self):
        # Isolate inherited global paths in the old interpreter from any active 16 runner.
        for command in ('freeze','score'):
            subprocess.run([sys.executable,'-B','-m','experiments.minimal16.forensic',command],
                           check=True,cwd=f.ROOT,capture_output=True,timeout=90)
        pre = {r['key']:r for r in f.read(f.OUT/'pre.json')}
        rows = f.read(f.OUT/'reviews.json')
        by = {r['key']:r for r in rows}
        for key in ('B-T1-101','B-T5-101','B-N3-404'):
            r = pre[key]
            self.assertEqual(r['raw']['intent']['choice'],'inspect_original')
            self.assertEqual(r['raw']['intent']['source'],'user_decision')
            self.assertEqual(r['entry_result'],'format_error')
            self.assertNotIn(key,by)
        early = [r for r in pre.values() if str(r['case']) in ('1','2')]
        self.assertEqual(len(early),12)
        self.assertTrue(all(r['additions']=='no' and r['empty'] and r['plan'] for r in early))
        self.assertTrue(all(x['retained']==x['prior'] for x in rows))
        self.assertEqual({r['key'] for r in rows if r['sensitivity_rejected_only']},
                         {'B-4-202','B-4-303','B-N1-404','B-T3-101'})
        self.assertTrue(all(r['grant_observation_truth_match'] and r['outcome']=='met'
                            for r in rows if r['sensitivity_rejected_only']))
        self.assertFalse(by['B-R1-101']['grant_observation_truth_match'])
        self.assertTrue(all(v['same_rotation'] for v in by['B-R1-101']['frame_checks'].values()))
        for seed in (101,202,303):
            r = by[f'B-5-{seed}']
            self.assertEqual(r['independent_confirmations'],7)
            self.assertEqual(r['warnings'],[] if seed==202 else ['unrelated clause citation Q0'])
        self.assertEqual({r['outcome'] for r in rows if r['sensitivity_empty_and_new_only']},{'met','partial'})
        self.assertEqual([r['delta'] for r in f.read(f.OUT/'coordinates.json')],
                         [[.3,.3,0],[0,0,.3],[.6,.4,.15],[.7,.2,.1]])
