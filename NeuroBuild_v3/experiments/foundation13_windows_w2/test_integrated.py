"""Use the same claim, send barrier, storage, confirmations, and replay with an offline socket."""
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core
from core import (LAB, SEAL, create, data, decode, digest, dw, encode, get, original,
                  packets, put, shared_lock)
import journal
from device import backend, model
import score


class Reply(io.BytesIO):
    status = 200
    def __init__(self,raw):
        super().__init__(raw)
        self.length = len(raw)


class FakeDevice:
    def __init__(self, folder, items, fault=None):
        self.folder, self.items, self.fault = folder,items,fault
        self.guard = threading.RLock()
        self.sock = self
        self.failed = False
        self.posts = []

    def health(self):
        if self.failed:
            raise dw.Stop("monitor failure")

    def start(self):
        create(self.folder)

    def ready(self,n):
        self.health()
        return 2*n

    def prepare(self,n):
        self.pending = n
        if self.fault=="before":
            self.failed=True

    def connect(self):
        if self.fault=="connect":
            raise ConnectionError("offline")
        if self.fault=="after":
            self.failed=True
        if self.fault=="race":
            # Hold the monitor lock across a failure as a real failed sample does.
            acquired = threading.Event()
            def latch():
                with self.guard:
                    acquired.set()
                    time.sleep(.02)
                    self.failed=True
            t = threading.Thread(target=latch)
            t.start()
            acquired.wait(2)
        self.sock=self
        return self

    def request(self,method,path,body,headers):
        if (method,path,body) != ("POST","/api/chat",self.items[self.pending][0]):
            raise AssertionError("wrong post")
        self.posts.append(body)

    def getresponse(self):
        if self.fault=="lost":
            raise ConnectionResetError("lost")
        if self.fault=="during":
            self.failed=True
        return Reply(self.items[self.pending][1])

    def after(self,n,clock):
        self.health()
        return dict(after=n*2+1, runner=7, pilot=1 if n else None)

    def close(self):
        if self.sock is self:
            return  # Client.close during exchange.
        doc = dict(mock=True, empty=self.fault!="exit", port_free=True,
                   returned=self.fault!="return", errors=[], monitor=self.failed, pilot=1,
                   samples=580, release=dict(seconds=3))
        put(self.folder/"release.json",doc)
        return doc


class Client:
    def __init__(self,fake):
        self.sock, self.request, self.getresponse = fake,fake.request,fake.getresponse

    def close(self):
        pass


class Offline(FakeDevice):
    def connect(self):
        return Client(super().connect())

    def close(self):
        self.sock = None
        return super().close()


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan=packets()
        replies=original.Fixture().replies
        cls.items=[(body,replies[k]) for k,body in cls.plan.items()]

    def setUp(self):
        (LAB/"tmp").mkdir(parents=True,exist_ok=True)
        tmp=tempfile.TemporaryDirectory(dir=LAB/"tmp")
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/"mock"
        clock=patch.object(journal,"now",time.perf_counter_ns)
        clock.start()
        self.addCleanup(clock.stop)

    def session(self,fault=None,plan=None):
        dev=Offline(self.root/"service",self.items,fault)
        return journal.Session(self.root,plan or self.plan,SEAL,dev,mock=True)

    def test_complete_mock_and_independent_score(self):
        s=self.session()
        s.collect()
        self.assertEqual(s.device.posts,list(self.plan.values()))
        replies,latency,_=journal.finish(self.root,self.plan,SEAL,mock=True,write=True)
        results=score.evaluate(replies,latency_ms=latency)
        self.assertTrue(results["mock"])
        self.assertEqual(len(results["rows"]),288)
        self.assertEqual(results["quoted_contact"]["states"],4896)
        command = """import sys
sys.path.insert(0,sys.argv[1])
from core import *
import journal,score
out,lat,_=journal.finish(Path(sys.argv[2]),packets(),SEAL,mock=True)
print(digest(score.encode(score.evaluate(out,latency_ms=lat))))"""
        second=subprocess.check_output([sys.executable,"-I","-B","-c",command,
                                        str(core.HERE),str(self.root)]).decode().strip()
        self.assertEqual(second,digest(score.encode(results)))
        with self.assertRaises(FileExistsError):
            self.session()
        with self.assertRaises(dw.Stop):
            s.one(290)
        for name in ("000.reserve","147.response","288.confirmed","289.anchor"):
            path=self.root/"events"/name
            raw=get(path)
            try:
                path.write_bytes(raw[:-1])
                with self.assertRaises((ValueError,dw.Stop)):
                    journal.finish(self.root,self.plan,SEAL,mock=True)
            finally:
                path.write_bytes(raw)
        put(self.root/"events/extra.partial",b"x")
        with self.assertRaises(dw.Stop):
            journal.finish(self.root,self.plan,SEAL,mock=True)

    def test_mutation_and_order(self):
        incorrect=dict(self.plan)
        incorrect[next(iter(incorrect))]+=b" "
        for wrong in (incorrect,dict(reversed(self.plan.items()))):
            with self.assertRaises(ValueError):
                self.session(plan=wrong)
        self.assertFalse(self.root.exists())

    def test_shared_lock_and_w1_conflict(self):
        path=self.root.parent/"shared.lock"
        with shared_lock(path):
            with self.assertRaises(OSError):
                with shared_lock(path):
                    self.fail()
            with self.assertRaises(OSError):
                with path.open("a+b") as f:
                    import msvcrt
                    msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        self.assertFalse(path.exists())
        with path.open("a+b"):
            with self.assertRaises(FileExistsError):
                with shared_lock(path):
                    self.fail()
        with patch.object(core,"W1",self.root.parent):
            put(self.root.parent/"dispatch.json",b"{}")
            with self.assertRaises(dw.Stop):
                core.w1_idle()

    def test_duplicate_and_over_budget(self):
        s=self.session()
        s.device.start()
        s.state="ready"
        s.one(0)
        for n in (0,2,290,-1):
            with self.assertRaises(dw.Stop):
                s.one(n)
        self.assertEqual(len(s.device.posts),1)
        path=s.events/"000.response"
        path.write_bytes(get(path)+b" ")
        with self.assertRaises(dw.Stop):
            s.one(1)
        self.assertEqual(len(s.device.posts),1)

    def failure(self,kind,reserved,num):
        s=self.session(kind)
        with self.assertRaises((dw.Stop,OSError)):
            s.collect()
        self.assertEqual(len(s.device.posts),num)
        self.assertEqual((s.events/"000.reserve").exists(),reserved)
        self.assertEqual(data(self.root/"interrupted.json")["confirmed"],0 if num<290 else 290)
        self.assertFalse((self.root/"completed.json").exists())
        with self.assertRaises(dw.Stop):
            s.one(s.n)
        with self.assertRaises(FileExistsError):
            self.session()
        with self.assertRaises(dw.Stop):
            journal.finish(self.root,self.plan,SEAL,mock=True)

    def test_before_reserve(self):
        self.failure("before",False,0)

    def test_after_reserve(self):
        self.failure("after",True,0)

    def test_sample_failed_while_connecting(self):
        self.failure("race",True,0)

    def test_connect_failure(self):
        self.failure("connect",True,0)

    def test_reply_lost(self):
        self.failure("lost",True,1)

    def test_during_send(self):
        self.failure("during",True,1)

    def test_resource_failure(self):
        self.failure("return",True,290)

    def test_child_not_closed(self):
        self.failure("exit",True,290)

    def test_unknown_desktop_and_compute_denied(self):
        import device
        info=dict(entry=[100,2,1,"TabTip.exe"],path=str(Path(os.environ["ProgramFiles"])/
                  "Common Files/microsoft shared/ink/TabTip.exe"),activity=["Cuda"],
                  graphics=64,compute=64,sha="checked")
        pid=33
        table={pid:tuple(info["entry"])}
        with patch.object(device,"image",return_value=info["path"]), patch.object(
                device,"file_hash",return_value=info["sha"]):
            with self.assertRaises(dw.Stop):
                device.verify_extra(pid,info,table,{"TabTip.exe":"checked"})
            info["activity"]=[]
            with self.assertRaises(dw.Stop):
                device.verify_extra(pid,info,table,{})
            self.assertEqual(device.verify_extra(pid,info,table,{"TabTip.exe":"checked"}),table[pid])

    def test_invalid_hardware(self):
        row='msg="inference compute" library=CUDA filter_id=sample default context\n'
        good=row+'using device CUDA0\noffloaded 65/65 layers to GPU'
        backend(good,"sample",True,0)
        for bad in (good.replace("65/65","64/65"),good.replace("sample","unknown"),
                    good+" library=Vulkan",good+" out of memory"):
            with self.assertRaises(dw.Stop):
                backend(bad,"sample",True,0)


if __name__=="__main__":
    unittest.main()
