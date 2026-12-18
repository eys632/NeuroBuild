"""One-shot W2 transport. The only payloads come from the original ordered plan."""
import time
from core import (BUDGET, LIVE, LAB, MODEL, NS, ORDER, SEAL, STUDY, decode, digest, encode, file_hash,
                  original, put, get, data, private, require, now, create, w1_idle)


def begin(seal, mock):
    return encode(dict(study=STUDY, host_seal=seal, w1=SEAL, plan=ORDER, budget=BUDGET, mock=mock))


def valid_release(doc, mock):
    require(doc.get("mock",False) is mock and doc["returned"] is True and doc["empty"] is True
            and doc["port_free"] is True and not doc["errors"] and not doc["monitor"]
            and doc["samples"] > 0 and doc["pilot"] > 0 and doc["release"]["seconds"] >= 3,
            "incomplete W2 release")


def proof(row, raw, n, reserve, mock):
    stage = original._stage(raw,original.PHASES[n],mock)
    clock = row["clock"]
    require(row["n"] == n and row["stage"] == stage and row["response"] == digest(raw)
            and row["reservation"] == digest(reserve) and row["before"] < row["after"]
            and row["runner"] and (not n or row["pilot"] > 0)
            and clock["start"] <= clock["sent"] < clock["headers"] <= clock["end"]
            and clock["end"]-clock["start"] <= 100*NS, "receipt mismatch")
    if not mock:
        item = decode(raw)
        require(item["model"] == MODEL and (not n or
                (item["eval_count"] > 0 and item["prompt_eval_count"] > 0
                 and item["eval_duration"] > 0)), "generation metadata missing")
    return row


def lane(root,mock):
    require(type(mock) is bool and (root == LIVE if not mock else
            root.is_relative_to(LAB/"tmp") and root != LAB/"tmp"), "invalid ledger path")
    private(root)


class Session:
    def __init__(self, root, plan, seal, device, *, mock):
        lane(root,mock)
        original._check(plan)
        self.seq = tuple(plan.items())
        self.root, self.device, self.mock = root, device, mock
        self.header = begin(seal,mock)
        self.chain = digest(self.header)
        self.n, self.state, self.sent = 0, "opening", 0
        if not mock:
            require(data(LAB/"dispatch.json") == dict(seal=seal,budget=BUDGET,study=STUDY)
                    and digest(get(LAB/"freeze.json")) == seal, "missing single grant")
        self.seal = seal
        create(root)
        put(root/"begin.json",self.header)
        self.events = create(root/"events")

    def check(self,n):
        require(0 <= n < 290 and n == self.n == self.sent and self.state in ("ready","reserved"),
                "wrong index, state or exhausted budget")
        if not self.mock:
            w1_idle()
            require(data(LAB/"dispatch.json") == dict(seal=self.seal,budget=BUDGET,study=STUDY)
                    and digest(get(LAB/"freeze.json")) == self.seal, "grant changed")
        require(get(self.root/"begin.json") == self.header and
                not any((self.root/x).exists() for x in ("interrupted.json","completed.json")),
                "inactive or changed session")
        if n:
            prev = self.events/f"{n-1:03}"
            last = get(prev.with_suffix(".confirmed"))
            require(digest(last) == self.chain == get(prev.with_suffix(".anchor")).decode()
                    and digest(get(prev.with_suffix(".response"))) == decode(last)["response"]
                    and digest(get(prev.with_suffix(".reserve"))) == decode(last)["reservation"],
                    "predecessor changed")
        self.device.health()

    def one(self,n):
        require(self.state == "ready" and n == self.n < 290, "inactive, duplicate, or over budget")
        key, body = self.seq[n]
        token = original._reserve(self.chain,n,key,body)
        base = self.events/f"{n:03}"
        dev = self.device
        dev.prepare(n)
        with dev.guard:
            self.check(n)
            dev.ready(n)
            put(base.with_suffix(".reserve"), token)
            self.state = "reserved"
        # The monitor can latch a failure during connect. Nothing has been sent.
        client = dev.connect()
        raw = b""
        try:
            with dev.guard:
                self.check(n)
                require(get(base.with_suffix(".reserve")) == token and
                        not any(base.with_suffix(ext).exists() for ext in
                                (".sent",".response",".confirmed",".anchor")), "reservation drift")
                before = dev.ready(n)
                require(dev.pending == n and client.sock is not None, "lost request ownership")
                dev.sock = client.sock
                self.state = "dispatch_unknown"
                clock = dict(start=now(),wall_ns=time.time_ns())
                dev.t0 = clock["start"]
                # watch() records failure under this exact guard. No check/send gap.
                dev.health()
                self.sent += 1
                client.request("POST","/api/chat",body,{"Content-Type":"application/json"})
                clock["sent"] = now()
            put(base.with_suffix(".sent"),clock.copy())
            with client.getresponse() as response:
                clock["headers"] = now()
                size = response.length
                raw = response.read(1048577)
                clock["end"] = now()
                put(base.with_suffix(".response"),raw)
                self.state = "received_unverified"
                require(response.status == 200 and size in (None,len(raw)),"invalid HTTP body")
        except BaseException as exc:
            partial = getattr(exc,"partial",None)
            if partial:
                put(base.with_suffix(".partial"),partial)
            raise
        finally:
            with dev.guard:
                dev.sock = dev.t0 = None
            client.close()
        stage = original._stage(raw,original.PHASES[n],self.mock)
        evidence = dev.after(n,clock)
        receipt = dict(n=n,stage=stage,reservation=digest(token),response=digest(raw),
                       clock=clock,before=before,**evidence)
        with dev.guard:
            dev.health()
            require(get(base.with_suffix(".reserve"))==token and
                    get(base.with_suffix(".response"))==raw, "in-flight record drift")
            proof(receipt,raw,n,token,self.mock)
            self.chain = put(base.with_suffix(".confirmed"), receipt)
            put(base.with_suffix(".anchor"),self.chain.encode())
            self.n += 1
            self.state = "ready"
        return receipt

    def collect(self):
        dev = self.device
        try:
            try:
                dev.start()
                self.state = "ready"
                for n in range(290):
                    receipt = self.one(n)
                    if not self.mock and (n in (0,1,2,289) or (n-1)%12 == 0):
                        print("confirmed",self.n,"used",round(receipt["used"]),"free",
                              round(receipt["free"]),"temp",receipt["temp"],flush=True)
                self.state = "return"
            finally:
                doc = dev.close()
            valid_release(doc,self.mock)
            require(self.sent == self.n == 290, "short ledger")
            self.state = "released"
        except BaseException as exc:
            self.interrupt(exc)
            raise

    def interrupt(self,exc):
        path = self.root/"interrupted.json"
        if not path.exists():
            put(path,dict(confirmed=self.n, submitted_upper=self.sent, state=self.state,
                          error=str(exc),time_ns=time.time_ns()))
        self.state = "halted"


def recover(root,plan,seal,*,mock,partial=False):
    """Never sends. A prefix is not authorization to skip or resume a request."""
    lane(root,mock)
    original._check(plan)
    start = get(root/"begin.json")
    require(start == begin(seal,mock), "changed begin")
    chain, responses, latency, receipts = digest(start), {}, {}, []
    if not partial:
        require(not (root/"interrupted.json").exists() and
                len(list((root/"events").iterdir())) == 1450, "interrupted or missing files")
    for n,(key,body) in enumerate(plan.items()):
        path = root/"events"/f"{n:03}"
        if partial and not path.with_suffix(".anchor").exists():
            break
        reserve = get(path.with_suffix(".reserve"))
        require(reserve == original._reserve(chain,n,key,body), "different request or order")
        raw = get(path.with_suffix(".response"))
        blob = get(path.with_suffix(".confirmed"))
        receipt = proof(decode(blob),raw,n,reserve,mock)
        chain = digest(blob)
        clock = receipt["clock"]
        require(get(path.with_suffix(".anchor")) == chain.encode() and
                data(path.with_suffix(".sent")) == {k:clock[k] for k in ("start","wall_ns","sent")}
                and (not n or clock["start"]>=receipts[-1]["clock"]["end"]), "broken anchor or clock")
        receipts.append(receipt)
        if n>=2:
            responses[key] = raw
            latency[key] = None if mock else (clock["end"]-clock["start"])/1e6
    return responses,latency,receipts,chain


def finish(root,plan,seal,*,mock,write=False):
    answers,latency,receipts,chain = recover(root,plan,seal,mock=mock)
    folder = root.parent/"service" if not mock else root/"service"
    release = data(folder/"release.json")
    valid_release(release,mock)
    doc = dict(chain=chain, mock=mock, seal=seal, release=digest(get(folder/"release.json")))
    if not mock:
        from telemetry import audit
        require(data(root.parent/"postflight.json") == dict(locks=True, port=True,
                image=True, sources=True, detached=True), "unverified postflight")
        doc["telemetry"] = audit(folder,receipts)
        doc["evidence"] = {f.name:file_hash(private(f)) for f in folder.iterdir() if f.is_file()}
        doc["postflight"] = digest(get(root.parent/"postflight.json"))
    if write:
        put(root/"completed.json",doc)
        put(root.parent/("completion.sha256" if not mock else root.name+".sha256"),digest(encode(doc)).encode())
    require(get(root/"completed.json") == encode(doc) and
            get(root.parent/("completion.sha256" if not mock else root.name+".sha256")) ==
            digest(encode(doc)).encode(),"broken completion")
    return answers,latency,doc
