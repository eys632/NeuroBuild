"""The 96 private source packets are read verbatim. Only the two setup packets are new."""
import json

from p02_paths import P01
import dispatch10
import guard10
import stage10 as st
from stage10 import encode, require, sha, source

LOAD, PILOT = "preload-p02", "pilot-p02"
LIMITS = dict(preload=1, pilot=1, natural=72, diagnostic=24)


def setup():
    load = encode(dict(model=guard10.MODEL, messages=[], stream=False, keep_alive="15m",
                       options=dict(num_ctx=16384)))
    pilot = guard10.packet([
        dict(role="system", content="한국어 글쓰기 점검입니다. 본문만 출력하세요."),
        dict(role="user", content="고요한 새벽 바닷가에서 파도 소리와 하늘빛이 시간에 따라 "
             "어떻게 달라지는지 공백 포함 900~1100자의 한국어 산문 한 편을 쓰세요.")], 101)
    dispatch10._live_packet(pilot, None)
    require(sha(pilot) != sha(guard10.pilot_bytes()), "old pilot prohibited")
    return {LOAD: load, PILOT: pilot}


def packets():
    folder = P01 / "phase1/requirements"
    manifest = source(folder / "requirements.json")
    require(sha(manifest) == st.REQUIREMENTS, "original requirement seal")
    main = []
    for n, item in enumerate(json.loads(manifest)["order"], 1):
        require(item["file"] == f"{n:03}.request.json", "noncanonical source")
        raw = source(folder / item["file"])
        require(len(raw) == item["size"] and sha(raw) == item["sha256"], "changed request")
        main.append((item["key"], raw))
    require(len(main) == 96 and main == st.plans()[1], "order, byte or seed mismatch")
    requests = dict([*setup().items(), *main])
    require(len(requests) == len(set(requests.values())) == 98, "duplicate packet")
    return requests


def kinds(requests):
    keys = list(requests)
    require(keys[:2] == [LOAD, PILOT] and keys[2:] == list(guard10.SLOTS), "wrong request plan")
    return {key: ("preload" if key == LOAD else "pilot" if key == PILOT
                  else "diagnostic" if key.startswith("diagnostic-") else "natural") for key in keys}


def load_ok(raw):
    try:
        reply = dispatch10._loads(raw)
        return (reply["model"] == guard10.MODEL and reply["done"] is True
                and reply["done_reason"] == "load" and not reply.get("error")
                and all(type(reply.get(k, 0)) is int and reply.get(k, 0) == 0
                        for k in ("eval_count", "prompt_eval_count"))
                and not any(reply.get("message", {}).get(k) for k in ("thinking", "content", "tool_calls"))
                and not reply.get("response"))
    except (AttributeError, ValueError, KeyError, TypeError, RecursionError):
        return False
