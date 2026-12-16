"""No real GPU, lock, listener, journal or launch is used here."""
from argparse import Namespace
from copy import deepcopy
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paths_r import LAB
import host_r
import run_r
import plan13
import plan_r
from stage10 import sha


class Boundaries(unittest.TestCase):
    def test_each_approval_needed_before_preflight(self):
        args=Namespace(execute=True,approve_193=True,approve_preload=True,
                       approve_pilot=True,host_clear=True,seal='a'*64)
        with patch.object(run_r,'read_seal',side_effect=AssertionError('tried to proceed')):
            for k in vars(args):
                copy=deepcopy(args)
                setattr(copy,k,False)
                with self.assertRaises(ValueError):
                    run_r.execute(copy)

    def test_smi_timeout_no_nvml_fallback(self):
        with tempfile.TemporaryDirectory(dir=LAB/'tmp') as d, \
                patch.object(host_r.local,'config',return_value={'gpu_uuid':'synthetic'}), \
                patch.object(host_r.subprocess,'run',side_effect=subprocess.TimeoutExpired('fixture',1)) as probe:
            with self.assertRaises(subprocess.TimeoutExpired):
                host_r.probe(Path(d)/'test','preflight')
            self.assertEqual(probe.call_count,1)

    def test_stop_has_no_device_probe_or_success_claim(self):
        from contextlib import nullcontext
        with tempfile.TemporaryDirectory(dir=LAB/'tmp') as d, \
                patch.object(run_r,'LIVE',Path(d)), \
                patch.object(run_r.local,'gpu_lock',return_value=nullcontext()), \
                patch.object(run_r.local,'listener',return_value=None), \
                patch.object(host_r,'probe',side_effect=AssertionError('unexpected GPU retry')):
            run_r.stopped_resources()
            status = json.loads((Path(d)/'after-stop.json').read_bytes())
            self.assertFalse(status['device_return_verified'])
            self.assertTrue(status['lock_reacquired_and_freed'])
            self.assertTrue(status['port_free'])
            self.assertIsNone(status['remaining_pids'])
            self.assertFalse((Path(d)/'returned.json').exists())

    def test_exact_partition_and_byte_guard(self):
        plan = plan13.make_plan()[0]
        suffix = plan_r.from_original(plan)
        self.assertEqual(list(suffix.items())[2:],list(plan.items())[97:])
        old = {sha(v) for v in list(plan.values())[2:97]}
        new = {sha(v) for v in list(suffix.values())[2:]}
        self.assertEqual((len(old),len(new),len(old&new),len(old|new)),(95,193,0,288))
        self.assertEqual([*suffix][2],'f8-b-101-D')
        for i in (2,98,194):
            changed = suffix.copy()
            changed[list(changed)[i]] += b' '
            with self.assertRaises(ValueError):
                plan_r.validate(changed)

    def test_release_requires_this_baseline(self):
        card=dict(index=3,mib=41,compute={})
        host=dict(port_free=True,uid='own',card=card,wall_ns=2,samples=3)
        begin=dict(seal='s',host=host)
        final=dict(seal='s',lock_reacquired_and_freed=True,host=dict(host,wall_ns=8,samples=1))
        end=dict(returned=True,wall_ns=7,monitor_ok=True,service_exited=True,pins_exited=True,
                 port_free=True,remaining=[],devices={'own':card,'peer':dict(compute={19:300})})
        run_r.verify_return(begin,end,final,'s')
        for update in (dict(mib=42),dict(compute={5:8}),dict(index=1)):
            with self.assertRaises(ValueError):
                run_r.verify_return(begin,end,dict(final,host=dict(final['host'],card=dict(card,**update))),'s')
        for k in ('returned','monitor_ok','service_exited','pins_exited','port_free'):
            with self.assertRaises(ValueError):
                run_r.verify_return(begin,dict(end,**{k:False}),final,'s')
        with self.assertRaises(ValueError):
            run_r.verify_return(begin,end,dict(final,lock_reacquired_and_freed=False),'s')
