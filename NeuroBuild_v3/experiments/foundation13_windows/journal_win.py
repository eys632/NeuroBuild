"""One exclusive directory per attempt. Never continue from a partially written prefix."""
from contextlib import nullcontext
import hashlib
import time

import reconstruct
from storage import LAB, MODEL, STUDY, decode, digest, encode, folder, lock, read, require, safe, save

LIVE = LAB / "live"
MOCK = LAB / "mock"
PHASES = ("load", "pilot") + ("main",) * 288
FINGERPRINT = "33592139408e47ff0cdcf71a68578569044513835944d00ec3c7d1f1fae33d9b"


def _check(plan):
    require(len(plan) == len(set(plan.values())) == 290 and
            reconstruct.fingerprints(plan) == FINGERPRINT, "changed packet, order or budget")


def _stage(raw, phase, mock):
    require(type(raw) is bytes and 0 < len(raw) <= (1 << 20), "missing or oversized reply")
    doc = decode(raw)
    require(type(doc) is dict and not doc.get("error") and doc.get("mock", False) is mock,
            "unexpected envelope source")
    if phase == "load":
        require(reconstruct._setup.load_ok(raw), "not a zero-generation load")
        return "load"
    reply = reconstruct.dispatch._normalize(raw)
    require(reply["stage"] in ("ok", "truncated"), "invalid chat envelope")
    if phase == "pilot":
        require(reply["stage"] == "ok" and reply["text"].strip(), "pilot failed")
    return reply["stage"]


def _release(root, mock):
    if mock:
        return {"mock": True}
    raw = read(root / "service/released.json")
    doc = decode(raw)
    require(doc["returned"] is True and doc["monitor_ok"] is True and doc["complete"] is True
            and doc["posts"] == doc["confirmed"] == 290 and doc["pilot_positive"] > 0
            and not doc["remaining"] and doc["listener"] is None and not doc["error"],
            "device release not proven")
    service = root / "service"
    require(doc["samples"] > 0 and not doc["pending"] and not doc["cleanup_errors"]
            and not doc["monitor_error"] and not doc["final"]["compute"], "unclean shutdown")
    # Include the raw observation stream and startup records in the completion seal.
    inventory = {}
    for name in ("child.log", "preflight-0.json", "preflight-1.json", "preflight-2.json"):
        blob = read(service / name)
        require(blob, "missing service evidence")
        inventory[name] = digest(blob)
    baseline = decode(read(service / "preflight-2.json"))
    require(baseline["uuid"] == doc["final"]["uuid"]
            and doc["final"]["used_mib"] <= baseline["used_mib"], "return mismatch")
    trace = hashlib.sha256()
    count = 0
    with safe(service / "monitor.jsonl").open("rb") as stream:
        for line in stream:
            require(line.endswith(b"\n"), "incomplete sample")
            trace.update(line)
            count += 1
    require(count == doc["samples"], "missing observations")
    inventory["monitor.jsonl"] = trace.hexdigest()
    return {"mock": False, "service_release": digest(raw), "evidence": inventory}


def _proof(root, n, key, body, raw, mock):
    if mock:
        return None
    before, after = (read(root / "service" / f"{n:03d}-{part}.json") for part in ("before", "after"))
    initial, evidence = decode(before), decode(after)
    clock = evidence["clock"]
    require(initial["key"] == evidence["key"] == key and initial["posts"] == n
            and evidence["posts"] == n + 1 and (n == 0 or evidence["pilot_positive"] > 0)
            and clock["start"] <= clock["sent"] < clock["headers"] <= clock["end"]
            and read(root / "service" / f"{n:03d}.response") == raw,
            "mismatched service record")
    require(evidence["request_sha256"] == digest(body) and evidence["response_sha256"] == digest(raw),
            "device evidence disagrees with ledger")
    return [digest(before), digest(after)]


def _begin(seal, mock):
    return encode(dict(study=STUDY, seal=seal, plan=FINGERPRINT, mock=mock, posts=290))


def _reserve(previous, n, key, body):
    return encode(dict(previous=previous, n=n, phase=PHASES[n], key=key, request=digest(body)))


def _receipt(root, mock, reservation, n, key, body, raw, ns):
    require(type(ns) is int and ns >= 0, "latency")
    return encode(dict(n=n, reservation=reservation, response=digest(raw), elapsed_ns=ns,
                       stage=_stage(raw, PHASES[n], mock), proof=_proof(root, n, key, body, raw, mock)))


def collect(root, seal, plan, transport, *, mock):
    """transport is a context manager. The caller also holds the live GPU lock."""
    require(type(mock) is bool and (root != LIVE if mock else root == LIVE), "wrong lane")
    _check(plan)
    frozen = tuple(plan.items())
    folder(root, new=True)  # permanent single-use claim, even after process death
    with lock(root / "journal.lock"):
        chain = save(root / "begin.json", _begin(seal, mock))
        events = folder(root / "events", new=True)
        anchors = folder(root / "anchors", new=True)
        replies = folder(root / "replies", new=True)
        n, state = -1, "opening"
        try:
            with transport as sender:
                for n, (key, body) in enumerate(frozen):
                    state = "reserving"
                    reservation = save(events / f"{n:03}.reserve", _reserve(chain, n, key, body))
                    state = "dispatch_unknown"
                    started = time.perf_counter_ns()
                    raw = sender.post(key, body, PHASES[n])
                    ns = time.perf_counter_ns() - started
                    save(replies / f"{n:03}.response", raw)
                    state = "received_unverified"
                    receipt = _receipt(root, mock, reservation, n, key, body, raw, ns)
                    chain = save(events / f"{n:03}.confirmed", receipt)
                    save(anchors / f"{n:03}.sha256", chain.encode())
                state = "release"
            release = _release(root, mock)
            require(n == 289 and state == "release", "incomplete collection")
            save(root / "completed.json", encode(dict(chain=chain, **release)))
        except BaseException as error:
            save(root / "interrupted.json", encode(dict(index=n, state=state, error=type(error).__name__)))
            raise


def replay(root, seal, plan, *, mock):
    """Validate every wire digest in order; no transport or GPU calls."""
    _check(plan)
    require(type(mock) is bool and (root != LIVE if mock else root == LIVE), "lane mismatch")
    require(not (root / "interrupted.json").exists(), "interrupted")
    finish = read(root / "completed.json")
    begin = read(root / "begin.json")
    require(begin == _begin(seal, mock), "different run")
    chain = digest(begin)
    responses, latency = {}, {}
    for lane, count in (("events", 580), ("anchors", 290), ("replies", 290)):
        require(len(list((root / lane).iterdir())) == count, "journal inventory")
    for n, (key, body) in enumerate(plan.items()):
        reservation = read(root / "events" / f"{n:03}.reserve")
        require(reservation == _reserve(chain, n, key, body), "reservation mismatch")
        raw = read(root / "replies" / f"{n:03}.response")
        receipt = read(root / "events" / f"{n:03}.confirmed")
        ns = decode(receipt)["elapsed_ns"]
        require(receipt == _receipt(root, mock, digest(reservation), n, key, body, raw, ns),
                "receipt mismatch")
        chain = digest(receipt)
        require(read(root / "anchors" / f"{n:03}.sha256") == chain.encode(), "anchor mismatch")
        if n >= 2:
            responses[key] = raw
            if mock:
                latency[key] = None
            else:
                clock = decode(read(root / "service" / f"{n:03d}-after.json"))["clock"]
                latency[key] = (clock["end"] - clock["start"]) / 1e6
    require(finish == encode(dict(chain=chain, **_release(root, mock))), "completion mismatch")
    return responses, latency


class Fixture:
    """In-memory controls only. No URL, service or device."""
    def __init__(self):
        from score import mock_responses
        self.replies = {
            "preload-p02": encode(dict(model=MODEL, done=True, done_reason="load", mock=True)),
            "pilot-p02": encode(dict(model=MODEL, done=True, done_reason="stop", mock=True,
                                     message={"role": "assistant", "content": "synthetic"})),
            **mock_responses(),
        }

    def post(self, key, body, phase):
        return self.replies.pop(key)


def simulate(seal, plan):
    collect(MOCK, seal, plan, nullcontext(Fixture()), mock=True)
