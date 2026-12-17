"""Recompute the technical evidence locally. No model, network, GPU or study dispatch."""
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import probe
from observe import HERE, LAB, NS, W1, decode, encode, private, profile, read, require
from storage import digest
from integrity import verify_inputs
from policy import audit_external, check_row, limits, residency
import w2


def read_json(path):
    return decode(private(path).read_bytes())


def numbers(row):
    for k in ("engine", "identities", "owners"):
        row[k] = {int(p): obj for p,obj in row[k].items()}
    row["identities"] = {p: tuple(v) for p,v in row["identities"].items()}
    c = row["card"]
    c["compute"] = {int(p): x for p,x in c["compute"].items()}
    return row


def stats(rows):
    cards = [r["card"] for r in rows]
    return dict(samples=len(rows), used_max=max(c["used_mib"] for c in cards),
                free_min=min(c["free_mib"] for c in cards),
                util=max(c["util"] for c in cards), temp=max(c["temp"] for c in cards),
                watts=max(c["watts"] for c in cards), cpu=max(r["cpu"] for r in rows),
                ram_mib=max(r["ram_mib"] for r in rows))


def replay():
    cfg = profile()
    name = read_json(LAB/"technical")["directory"]
    require(re.fullmatch("attempt-[0-9]+", name), "wrong private path")
    run = private(LAB/name)
    start, finish = (read_json(run/n) for n in ("start.json","release.json"))
    require(start["live"] and start["inputs"] == verify_inputs() and
            read_json(run/"postflight.json") == dict(w1_same=True, lock_reacquired=True),
            "changed W1 inputs or incomplete postflight")
    require(finish["sent"] == finish["confirmed"] == 4 and finish["returned"]
            and finish["job_empty"] and finish["listener_free"] and finish["pending"] is None
            and all(not finish[k] for k in ("error","monitor","cleanup_errors","skew")),
            "not a clean technical run")
    for path, sha in start["code"].items():
        require(Path(path).name == path, "unexpected filename")
        raw = private(run/"exact-code"/path).read_bytes()
        require(digest(raw) == sha and raw.replace(b"\r\n", b"\n") ==
                (HERE/path).read_bytes().replace(b"\r\n", b"\n"), "probe source drift")
    catalog, = [f for f in LAB.glob("survey-*/background.json")
                if digest(private(f).read_bytes()) == start["background"]]
    known = {int(p):tuple(v["entry"]) for p,v in read_json(catalog).items()
             if v["entry"][-1].lower() != "python.exe"}
    birth = {int(p):x for p,x in finish["births"].items()}
    rows = [numbers(decode(b)) for b in private(run/"events.jsonl").read_bytes().splitlines()]
    service, = {r["listener"] for r in rows if r["listener"] is not None}
    runner, = {r["runner"] for r in rows if r["runner"] is not None}
    require(birth[runner][1] == service and birth[runner][3] == "llama-server.exe"
            and birth[service][3] == "ollama.exe" and birth[service][1] == rows[0]["observer"],
            "runner ancestry")
    observers = {p:v for p,v in rows[0]["identities"].items() if v[-1].lower() == "python.exe"
                 and rows[0]["observer"] in (p,v[1])}
    idle = [r for r in rows if r["stage"] == "idle"]
    limit = limits(idle)
    require(limit == read_json(run/"limits.json"), "threshold mismatch")
    for i, row in enumerate(rows):
        prev = rows[i-1] if i else None
        check_row(prev, row)
        card = row["card"]
        require(card["uuid"] == cfg["gpu_uuid"] and card["driver"] == cfg["driver"]
                and card["wddm"] and row["luid"] == rows[0]["luid"], "device drift")
        require(all(birth[p][0] == item["creation"] and birth[p][-1] == item["exe"]
                    for p,item in row["owners"].items()), "job identity drift")
        exited = {p for p in row["departed"] if prev and p in prev["owners"]
                  and p in prev["engine_pids"] and p not in row["identities"]
                  and p not in row["owners"] and p != service}
        audit_external(row, known, row["owners"], observers, exited)
        if row["runner"] is not None:
            require(row["listener"] == service and runner in row["owners"], "listener/runner drift")
            residency(row, runner, limit["high"])
    log = private(run/"child.log").read_text("utf-8", errors="replace")
    probe.backend(log, cfg["gpu_uuid"], True, 4)
    require(re.search(r"llama_context: n_ctx\s*=\s*16384\b", log)
            and "Ollama cloud disabled: true" in log, "context or cloud settings")
    require(len(list(LAB.glob("attempt-*/*.reserve"))) == 4 and
            len(list(LAB.glob("attempt-*/*.response"))) == 4, "extra reservations or responses")
    results, generated = [], []
    for n,(body, key) in enumerate(probe.deck()):
        ack = read_json(run/f"{n}.ok")
        response = private(run/f"{n}.response").read_bytes()
        reservation = read_json(run/f"{n}.reserve")
        require(ack == finish["results"][n] and n == ack["index"] == reservation["index"]
                and reservation["sha"] == start["plan"][n] == digest(body)
                and private(run/f"{n}.request").read_bytes() == body
                and digest(response) == ack["response"], "ledger mismatch")
        reply = decode(response)
        grade = probe.grade(reply, key)
        require(all(v == ack[k] for k,v in grade.items()), "grade drift")
        clock = ack["clock"]
        elapsed = (clock["end"]-clock["start"])/NS
        require(elapsed == ack["seconds_wall"] and (not n or
                clock["start"] > finish["results"][n-1]["after"]), "timing mismatch")
        if n:
            window = [r for r in rows if r["end"] <= ack["after"] and r["runner"] == runner]
            actual, count = w2.generation(window, clock, runner)
            generated.extend(actual)
            grade.update(cuda=count, input_s=reply["prompt_eval_duration"]/NS)
        else:
            ready, = [r for r in rows if r["end"] == ack["before"]]
            actual = [r for r in rows if r["start"] > clock["sent"] and r["end"] < clock["headers"]]
        results.append(dict(wall=elapsed, **grade, **stats(actual)))
    released = [r for r in rows if r["stage"] == "return"]
    final = w2.return_check(released, limit, set(birth))
    require(final["strict"] == finish["strict"], "legacy return mismatch")
    total = stats(rows)
    proposed = w2.admission(idle, total["used_max"]-limit["low"], ready)
    return dict(overall=total, inference=stats(generated), requests=results, released=final,
                runner_ps=sum("ps" in r for r in rows), w2_entry_mib=proposed["entry_mib"],
                largest_gap_ms=max(b[k]-a[k] for a,b in zip(rows,rows[1:])
                                   for k in ("start","nvml_start","nvml_end","end"))/1e6,
                discovery_races=len(finish["races"]), w1_memory=limit["w1_memory"],
                kernel_ticks=sum("kernel_overlap" in r for r in rows))


if __name__ == "__main__":
    print(encode(replay()).decode(), end="")
